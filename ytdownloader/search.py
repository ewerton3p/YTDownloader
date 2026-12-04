"""Busca de vídeos no YouTube usando yt-dlp (sem precisar de chave de API)."""
from __future__ import annotations

import time
import urllib.request
from dataclasses import dataclass
from datetime import datetime

import yt_dlp

from . import pt_parsing

PAGE_SIZE = 20


@dataclass
class VideoResult:
    video_id: str
    title: str
    channel: str
    duration: int | None  # segundos
    views: int | None
    timestamp: int | None = None  # data de publicação (aproximada na busca)
    exact_date: bool = False  # True quando a data é exata (link direto)
    live_status: str | None = None  # is_live | is_upcoming | was_live | None
    watching: int | None = None  # espectadores agora (lives)
    sort_timestamp: int | None = None  # data estimada só para ordenar (vídeos sem data)

    @property
    def url(self) -> str:
        return f"https://www.youtube.com/watch?v={self.video_id}"

    @property
    def thumbnail_url(self) -> str:
        # mqdefault = 320x180, leve e sempre disponível
        return f"https://i.ytimg.com/vi/{self.video_id}/mqdefault.jpg"

    @property
    def duration_text(self) -> str:
        if self.live_status == "is_live":
            return "🔴 AO VIVO"
        if self.live_status == "is_upcoming":
            return "Em breve"
        return format_duration(self.duration)

    @property
    def views_text(self) -> str:
        if self.live_status in ("is_live", "is_upcoming") and self.watching is not None:
            return f"{format_count(self.watching)} assistindo"
        return format_views(self.views)

    @property
    def published_text(self) -> str:
        if self.live_status == "is_live":
            return ""
        return format_published(self.timestamp, self.exact_date)


def format_duration(seconds: int | float | None) -> str:
    if not seconds:
        return "--:--"
    seconds = int(seconds)
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def format_count(n: int) -> str:
    """1234567 -> '1,2 mi'; 45300 -> '45 mil'; 812 -> '812'."""
    for size, suffix in ((1_000_000_000, "bi"), (1_000_000, "mi")):
        if n >= size:
            text = f"{n / size:.1f}".replace(".", ",").removesuffix(",0")
            return f"{text} {suffix}"
    if n >= 1_000:
        return f"{n // 1_000} mil"
    return str(n)


def format_views(views: int | None) -> str:
    if views is None:
        return ""
    count = format_count(views)
    if views == 1:
        return "1 visualização"
    # Como no YouTube em português: "1,2 mi de visualizações", "45 mil visualizações"
    return f"{count} {'de ' if count.endswith(('mi', 'bi')) else ''}visualizações"


def format_published(timestamp: int | None, exact: bool = False, now: float | None = None) -> str:
    """Data de publicação. A busca do YouTube só informa datas relativas ("há 3 anos"),
    então mostramos de forma relativa; com a data exata mostramos dd/mm/aaaa."""
    if not timestamp:
        return ""
    if exact:
        return datetime.fromtimestamp(timestamp).strftime("%d/%m/%Y")
    seconds = max(0, (now or time.time()) - timestamp)
    for unit_seconds, singular, plural in (
        (365 * 86400, "ano", "anos"),
        (30 * 86400, "mês", "meses"),
        (7 * 86400, "semana", "semanas"),
        (86400, "dia", "dias"),
        (3600, "hora", "horas"),
        (60, "minuto", "minutos"),
    ):
        value = int(seconds // unit_seconds)
        if value >= 1:
            return f"há {value} {singular if value == 1 else plural}"
    return "agora há pouco"


def entry_to_result(entry: dict, default_channel: str = "") -> VideoResult | None:
    video_id = entry.get("id")
    # Ignora canais e playlists ("YoutubeTab") que podem aparecer na busca
    if not video_id or entry.get("ie_key", "Youtube") != "Youtube":
        return None
    timestamp = entry.get("timestamp")
    exact = False
    if entry.get("upload_date"):  # link direto: temos a data exata
        try:
            timestamp = int(datetime.strptime(entry["upload_date"], "%Y%m%d").timestamp())
            exact = True
        except ValueError:
            pass
    return VideoResult(
        video_id=video_id,
        title=entry.get("title") or "(sem título)",
        channel=entry.get("channel") or entry.get("uploader") or default_channel,
        duration=entry.get("duration"),
        views=entry.get("view_count"),
        timestamp=timestamp,
        exact_date=exact,
        live_status=entry.get("live_status"),
        watching=entry.get("concurrent_view_count"),
    )


def is_url(query: str) -> bool:
    return query.strip().startswith(("http://", "https://", "www.", "youtube.com", "youtu.be"))


# Idioma pedido ao YouTube: "pt" = Português (Brasil). Sem isso o yt-dlp usa inglês
# e vídeos com título traduzido pelo autor aparecem com o título em inglês.
LANG = "pt"
pt_parsing.install()  # para o yt-dlp entender "há 3 anos" e "1,2 mi de visualizações"


def entries_of(info: dict) -> list[dict]:
    if info.get("_type") == "playlist":
        return [e for e in info.get("entries") or [] if e]
    return [info]


def flat_extract(target: str, playlist_items: str | None = None) -> dict:
    """Lê uma busca, canal ou vídeo sem baixar nada (só a lista e os dados básicos)."""
    opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": "in_playlist",
        "noplaylist": True,
        "extractor_args": {
            "youtube": {"lang": [LANG]},
            # Converte o "há 3 anos" da busca em data (aproximada)
            "youtubetab": {"approximate_date": [""]},
        },
    }
    if playlist_items:
        opts["playlist_items"] = playlist_items
    with yt_dlp.YoutubeDL(opts) as ydl:
        return ydl.extract_info(target, download=False)


def search_videos(query: str, start: int = 0,
                  count: int = PAGE_SIZE) -> tuple[list[VideoResult], bool]:
    """Pesquisa vídeos, página a página.

    Retorna (resultados, tem_mais). `start` é quantos resultados já foram carregados.
    Se `query` for um link do YouTube, retorna apenas esse vídeo.
    """
    query = query.strip()
    if not query:
        return [], False
    if is_url(query):
        info = flat_extract(query)
    else:
        info = flat_extract(f"ytsearch{start + count}:{query}", f"{start + 1}-{start + count}")

    entries = entries_of(info)
    results = [r for r in map(entry_to_result, entries) if r]
    has_more = not is_url(query) and len(entries) >= count
    return results, has_more


def fetch_thumbnail_bytes(url: str, timeout: float = 10) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()
