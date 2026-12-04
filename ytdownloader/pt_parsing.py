"""Ensina o yt-dlp a ler datas e visualizações da busca do YouTube em português.

O yt-dlp só entende esses textos em inglês ("3 years ago", "1.2M views"). Como
pedimos a busca em português (para ter os títulos traduzidos), os textos vêm como
"há 3 anos" e "1,2 mi de visualizações". Aqui envolvemos dois métodos internos do
extrator do YouTube para converter esses textos; se algo mudar numa versão futura
do yt-dlp, o código cai de volta no comportamento original sem quebrar.
"""
from __future__ import annotations

import calendar
import datetime as dt
import re

_UNITS_SECONDS = {
    "segundo": 1, "minuto": 60, "hora": 3600, "dia": 86400,
    "semana": 7 * 86400, "mês": 30 * 86400, "mes": 30 * 86400, "meses": 30 * 86400,
    "ano": 365 * 86400,
}
_RELATIVE_RE = re.compile(
    r"há\s+(\d+)\s+(segundo|minuto|hora|dia|semana|mês|mes|meses|ano)s?", re.IGNORECASE)
_COUNT_RE = re.compile(r"(\d[\d.,]*)\s*(mil|mi|bi)?\b", re.IGNORECASE)
_MULTIPLIERS = {"mil": 1_000, "mi": 1_000_000, "bi": 1_000_000_000}


def parse_relative_time_pt(text: str, now: dt.datetime | None = None) -> int | None:
    """'há 3 anos', 'Transmitido há 2 dias' -> timestamp aproximado."""
    match = _RELATIVE_RE.search(text or "")
    if not match:
        return None
    amount, unit = int(match.group(1)), match.group(2).lower()
    now = now or dt.datetime.now(dt.timezone.utc)
    when = now - dt.timedelta(seconds=amount * _UNITS_SECONDS[unit])
    return calendar.timegm(when.timetuple())


def parse_count_pt(text: str) -> int | None:
    """'1,2 mi de visualizações' -> 1200000; '59.118.021 visualizações' -> 59118021."""
    text = (text or "").strip()
    if not text:
        return None
    if text.lower().startswith("nenhuma"):
        return 0
    match = _COUNT_RE.search(text)
    if not match:
        return None
    number, suffix = match.group(1), (match.group(2) or "").lower()
    if suffix:
        value = float(number.replace(".", "").replace(",", "."))
        return int(round(value * _MULTIPLIERS[suffix]))
    digits = re.sub(r"[.,\s]", "", number)
    return int(digits) if digits.isdigit() else None


_installed = False


def install() -> None:
    """Aplica os ajustes no extrator do YouTube do yt-dlp (uma vez só)."""
    global _installed
    if _installed:
        return
    _installed = True
    try:
        from yt_dlp.extractor.youtube._base import YoutubeBaseInfoExtractor as Base
    except Exception:  # noqa: BLE001 - versão do yt-dlp sem esse módulo
        return

    # A aba "Vídeos" dos canais usa a função parse_count direto (não _get_count)
    try:
        from yt_dlp.extractor.youtube import _tab

        original_parse_count = _tab.parse_count

        def parse_count(text):
            if isinstance(text, str) and re.search(
                    r"visualiza|assistindo|\b(mil|mi|bi)\b", text, re.IGNORECASE):
                count = parse_count_pt(text)
                if count is not None:
                    return count
            return original_parse_count(text)

        _tab.parse_count = parse_count
    except Exception:  # noqa: BLE001
        pass

    original_time = getattr(Base, "_parse_time_text", None)
    original_count = getattr(Base, "_get_count", None)

    if original_time:
        def _parse_time_text(self, text, *args, **kwargs):
            ts = parse_relative_time_pt(text) if text else None
            if ts is not None:
                return ts
            return original_time(self, text, *args, **kwargs)

        Base._parse_time_text = _parse_time_text

    if original_count:
        def _get_count(self, data, *path_list):
            try:
                text = self._get_text(data, *path_list) or ""
                if re.search(r"visualiza|assistindo|\b(mil|mi|bi)\b", text, re.IGNORECASE):
                    count = parse_count_pt(text)
                    if count is not None:
                        return count
            except Exception:  # noqa: BLE001
                pass
            return original_count(self, data, *path_list)

        Base._get_count = _get_count
