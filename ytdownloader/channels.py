"""Canais favoritos: arquivo JSON, identificação do canal e vídeos recentes."""
from __future__ import annotations

import json
import re
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass

from .search import VideoResult, entries_of, entry_to_result, flat_extract
from .settings import config_dir

# Filtro "somente canais" da busca do YouTube
_CHANNEL_SEARCH = "https://www.youtube.com/results?search_query={}&sp=EgIQAg%253D%253D"
_CHANNEL_URL_RE = re.compile(
    r"(?:https?://)?(?:www\.|m\.)?youtube\.com/(@[\w.\-]+|channel/UC[\w-]{22}|c/[^/?#]+|user/[^/?#]+)",
    re.IGNORECASE)


@dataclass
class Channel:
    channel_id: str
    name: str
    url: str  # https://www.youtube.com/channel/UC...

    @property
    def videos_url(self) -> str:
        return self.url.rstrip("/") + "/videos"


class FavoritesStore:
    """Lista de canais favoritos salva em %APPDATA%\\YTDownloader\\favoritos.json."""

    def __init__(self, path=None):
        self.path = path or (config_dir() / "favoritos.json")
        self.channels: list[Channel] = []
        self.load()

    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.channels = [Channel(**{k: c[k] for k in ("channel_id", "name", "url")})
                             for c in data]
        except (OSError, ValueError, KeyError, TypeError):
            self.channels = []

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps([asdict(c) for c in self.channels], indent=2,
                                        ensure_ascii=False), encoding="utf-8")

    def contains(self, channel_id: str) -> bool:
        return any(c.channel_id == channel_id for c in self.channels)

    def add(self, channel: Channel) -> bool:
        if self.contains(channel.channel_id):
            return False
        self.channels.append(channel)
        self.save()
        return True

    def remove(self, channel_id: str) -> None:
        self.channels = [c for c in self.channels if c.channel_id != channel_id]
        self.save()


def _channel_base_url(text: str) -> str | None:
    """Converte link do canal ou @handle em https://www.youtube.com/<...>."""
    text = text.strip()
    if text.startswith("@") and " " not in text:
        return f"https://www.youtube.com/{text}"
    match = _CHANNEL_URL_RE.search(text)
    if match:
        return f"https://www.youtube.com/{match.group(1)}"
    return None


def resolve_channel(text: str) -> Channel:
    """Encontra um canal a partir do link, do @handle ou do nome.

    Levanta ValueError se não encontrar.
    """
    text = text.strip()
    if not text:
        raise ValueError("Informe o nome, o @ ou o link do canal.")

    base = _channel_base_url(text)
    if base is None:
        # Nome do canal: usa a busca do YouTube filtrada por canais
        info = flat_extract(_CHANNEL_SEARCH.format(urllib.parse.quote_plus(text)), "1-5")
        for entry in entries_of(info):
            url = entry.get("url") or ""
            base = _channel_base_url(url)
            if base:
                break
        if base is None:
            raise ValueError(f"Nenhum canal encontrado para “{text}”.")

    info = flat_extract(base + "/videos", "1-1")
    channel_id = info.get("channel_id") or info.get("id")
    if not channel_id or not str(channel_id).startswith("UC"):
        raise ValueError("Não consegui identificar esse canal.")
    name = info.get("channel") or info.get("uploader") or re.sub(
        r"\s+-\s+\w+$", "", info.get("title") or channel_id)
    return Channel(channel_id=channel_id, name=name,
                   url=f"https://www.youtube.com/channel/{channel_id}")


def channel_videos(channel: Channel, start: int = 0,
                   count: int = 20) -> tuple[list[VideoResult], bool]:
    """Vídeos mais recentes do canal (aba "Vídeos"), página a página."""
    info = flat_extract(channel.videos_url, f"{start + 1}-{start + count}")
    entries = entries_of(info)
    results = [r for r in (entry_to_result(e, channel.name) for e in entries) if r]
    _estimate_missing_dates(results)
    return results, len(entries) >= count


def _estimate_missing_dates(videos: list[VideoResult]) -> None:
    """Alguns vídeos (ex.: só para membros, recém-publicados) vêm sem data. Como a aba
    do canal é do mais novo para o mais antigo, usamos a data do vizinho mais novo
    (ou, no topo da lista, a do primeiro vídeo com data abaixo) só para ordenar."""
    newer: int | None = None
    for video in videos:
        if video.timestamp:
            newer = video.timestamp
        video.sort_timestamp = video.timestamp or newer
    first_dated = next((v.timestamp for v in videos if v.timestamp), None)
    for video in videos:
        if video.sort_timestamp is None and first_dated:
            video.sort_timestamp = first_dated + 1


def home_videos(channels: list[Channel], start: int = 0,
                page_size: int = 20) -> tuple[list[VideoResult], bool]:
    """Sugestões da Home: os vídeos mais recentes de cada canal favorito, misturados
    e ordenados do mais novo para o mais antigo. Cada página traz alguns vídeos a
    mais de cada canal (mais por canal quando há poucos canais)."""
    if not channels:
        return [], False
    per_channel = max(3, -(-page_size // len(channels)))
    page = start // page_size
    offset = page * per_channel

    errors: list[Exception] = []

    def fetch(channel: Channel):
        try:
            return channel_videos(channel, offset, per_channel)
        except Exception as exc:  # noqa: BLE001 - um canal com problema não derruba a Home
            errors.append(exc)
            return [], False

    with ThreadPoolExecutor(max_workers=min(6, len(channels))) as pool:
        pages = list(pool.map(fetch, channels))
    if len(errors) == len(channels):
        raise errors[0]

    videos = [v for results, _ in pages for v in results]
    videos.sort(key=lambda v: v.sort_timestamp or v.timestamp or 0, reverse=True)
    has_more = any(more for _, more in pages)
    return videos, has_more
