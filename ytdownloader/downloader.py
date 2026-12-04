"""Gerenciador de downloads paralelos baseado em yt-dlp.

Esta camada não conhece a interface gráfica: ela apenas emite eventos
(`DownloadEvent`) por meio de um callback. A interface coloca esses eventos
numa fila e os consome na thread principal do Tk.
"""
from __future__ import annotations

import itertools
import os
import re
import shutil
import threading
from dataclasses import dataclass, field
from typing import Callable

import yt_dlp
from yt_dlp.utils import DownloadCancelled, sanitize_filename

# Rótulo exibido -> altura máxima (None = sem limite, "audio" = só áudio)
QUALITIES: dict[str, int | str | None] = {
    "Melhor qualidade": None,
    "1080p": 1080,
    "720p": 720,
    "480p": 480,
    "360p": 360,
    "Somente áudio (M4A)": "audio",
}
DEFAULT_QUALITY = "720p"


def find_ffmpeg() -> str | None:
    """Procura o ffmpeg no PATH; se não houver, usa o binário do imageio-ffmpeg."""
    path = shutil.which("ffmpeg")
    if path:
        return path
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def filename_base(title: str | None) -> str:
    """Parte fixa do nome do arquivo.

    Usa o título mostrado na busca (que vem traduzido para o português); a página do
    vídeo devolve o título original, por isso não usamos o %(title)s do yt-dlp.
    """
    if not title:
        return "%(title)s"
    safe = sanitize_filename(title, restricted=False)
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", safe).strip(" .")[:150]
    return safe.replace("%", "%%") or "%(title)s"


def build_format_options(quality: str, has_ffmpeg: bool, title: str | None = None) -> dict:
    """Converte a qualidade escolhida em opções do yt-dlp."""
    target = QUALITIES.get(quality)
    base = filename_base(title)
    if target == "audio":
        return {
            "format": "ba[ext=m4a]/ba/b",
            "outtmpl": base + " [audio].%(ext)s",
        }

    sort = ["ext:mp4:m4a"]
    if isinstance(target, int):
        sort.insert(0, f"res:{target}")

    opts = {"format_sort": sort, "outtmpl": base + "%(height& [{}p]|)s.%(ext)s"}
    if has_ffmpeg:
        # Vídeo + áudio separados (necessário acima de 720p), mesclados pelo ffmpeg
        opts["format"] = "bv*+ba/b"
        opts["merge_output_format"] = "mp4"
    else:
        # Sem ffmpeg só dá para baixar arquivos que já vêm com áudio e vídeo juntos
        opts["format"] = "b/bv*+ba"
    return opts


@dataclass
class DownloadEvent:
    task_id: int
    kind: str  # queued | info | progress | status | done | error | cancelled
    progress: float = 0.0  # 0..1
    text: str = ""
    filepath: str | None = None


@dataclass
class DownloadTask:
    task_id: int
    url: str
    title: str
    quality: str
    directory: str
    cancel_event: threading.Event = field(default_factory=threading.Event)


class _Limiter:
    """Semáforo com limite ajustável em tempo de execução."""

    def __init__(self, limit: int):
        self._limit = max(1, limit)
        self._active = 0
        self._cond = threading.Condition()

    def set_limit(self, limit: int) -> None:
        with self._cond:
            self._limit = max(1, limit)
            self._cond.notify_all()

    def acquire(self, cancel_event: threading.Event) -> bool:
        with self._cond:
            while self._active >= self._limit:
                if cancel_event.is_set():
                    return False
                self._cond.wait(timeout=0.3)
            if cancel_event.is_set():
                return False
            self._active += 1
            return True

    def release(self) -> None:
        with self._cond:
            self._active -= 1
            self._cond.notify_all()


def format_bytes(num: float | None) -> str:
    if not num:
        return "?"
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024:
            return f"{num:.1f} {unit}".replace(".", ",")
        num /= 1024
    return f"{num:.1f} TB".replace(".", ",")


def format_eta(seconds: float | None) -> str:
    if seconds is None:
        return "--:--"
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


class _ProgressTracker:
    """Junta o progresso das partes (vídeo + áudio) em uma única porcentagem."""

    def __init__(self, part_sizes: list[int | None]):
        self.part_sizes = part_sizes or [None]
        self.n_parts = len(self.part_sizes)
        self.part_index = 0
        self.completed_bytes = 0
        self.all_sizes_known = all(self.part_sizes)

    def update(self, downloaded: int, total: int | None) -> float:
        if self.all_sizes_known:
            grand_total = sum(self.part_sizes)  # type: ignore[arg-type]
            value = (self.completed_bytes + downloaded) / grand_total
        else:
            frac = downloaded / total if total else 0.0
            value = (self.part_index + frac) / self.n_parts
        return max(0.0, min(1.0, value))

    def part_finished(self, total: int | None) -> None:
        self.completed_bytes += total or 0
        self.part_index = min(self.part_index + 1, self.n_parts)


class DownloadManager:
    def __init__(self, on_event: Callable[[DownloadEvent], None], max_parallel: int = 3):
        self._on_event = on_event
        self._limiter = _Limiter(max_parallel)
        self._ids = itertools.count(1)
        self._tasks: dict[int, DownloadTask] = {}
        self._lock = threading.Lock()
        self.ffmpeg_path = find_ffmpeg()

    @property
    def has_ffmpeg(self) -> bool:
        return self.ffmpeg_path is not None

    def set_max_parallel(self, value: int) -> None:
        self._limiter.set_limit(value)

    def add(self, url: str, title: str, quality: str, directory: str) -> DownloadTask:
        task = DownloadTask(next(self._ids), url, title, quality, directory)
        with self._lock:
            self._tasks[task.task_id] = task
        self._emit(task, "queued", text="Na fila...")
        threading.Thread(target=self._run, args=(task,), daemon=True,
                         name=f"download-{task.task_id}").start()
        return task

    def cancel(self, task_id: int) -> None:
        with self._lock:
            task = self._tasks.get(task_id)
        if task:
            task.cancel_event.set()

    def cancel_all(self) -> None:
        with self._lock:
            tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel_event.set()

    # ------------------------------------------------------------------ internos
    def _emit(self, task: DownloadTask, kind: str, **kwargs) -> None:
        self._on_event(DownloadEvent(task.task_id, kind, **kwargs))

    def _run(self, task: DownloadTask) -> None:
        if not self._limiter.acquire(task.cancel_event):
            self._finish(task, "cancelled", text="Cancelado")
            return
        try:
            self._download(task)
        except DownloadCancelled:
            self._finish(task, "cancelled", text="Cancelado")
        except Exception as exc:  # noqa: BLE001 - qualquer erro vira mensagem na tela
            if task.cancel_event.is_set():
                self._finish(task, "cancelled", text="Cancelado")
            else:
                self._finish(task, "error", text=_friendly_error(exc))
        finally:
            self._limiter.release()

    def _finish(self, task: DownloadTask, kind: str, **kwargs) -> None:
        self._emit(task, kind, **kwargs)
        with self._lock:
            self._tasks.pop(task.task_id, None)

    def _download(self, task: DownloadTask) -> None:
        self._emit(task, "status", text="Obtendo informações do vídeo...")
        final_path: list[str] = []
        tracker: _ProgressTracker | None = None

        def progress_hook(d: dict) -> None:
            if task.cancel_event.is_set():
                raise DownloadCancelled()
            if tracker is None:
                return
            status = d.get("status")
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if status == "downloading":
                value = tracker.update(d.get("downloaded_bytes") or 0, total)
                part = ""
                if tracker.n_parts > 1:
                    part = " · vídeo" if tracker.part_index == 0 else " · áudio"
                text = (f"{value * 100:5.1f}%  ·  {format_bytes(d.get('speed'))}/s  ·  "
                        f"faltam {format_eta(d.get('eta'))}{part}")
                self._emit(task, "progress", progress=value, text=text)
            elif status == "finished":
                tracker.part_finished(total or d.get("downloaded_bytes"))

        def postprocessor_hook(d: dict) -> None:
            if d.get("status") == "started" and d.get("postprocessor") in ("Merger", "FFmpegMerger"):
                self._emit(task, "status", progress=1.0, text="Juntando áudio e vídeo...")

        opts = {
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "noplaylist": True,
            "paths": {"home": task.directory},
            "progress_hooks": [progress_hook],
            "postprocessor_hooks": [postprocessor_hook],
            "post_hooks": [final_path.append],
            "windowsfilenames": True,
            "concurrent_fragment_downloads": 4,
            "retries": 5,
        }
        if self.ffmpeg_path:
            opts["ffmpeg_location"] = self.ffmpeg_path
        opts.update(build_format_options(task.quality, self.has_ffmpeg, task.title))

        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(task.url, download=False)
            if task.cancel_event.is_set():
                raise DownloadCancelled()

            parts = info.get("requested_formats") or [info]
            tracker = _ProgressTracker([f.get("filesize") or f.get("filesize_approx") for f in parts])
            self._emit(task, "info", text=_describe_format(info), progress=0.0)
            ydl.process_ie_result(info, download=True)

        if task.cancel_event.is_set():
            raise DownloadCancelled()
        path = final_path[-1] if final_path else None
        self._finish(task, "done", progress=1.0, text="Concluído", filepath=path)


def _describe_format(info: dict) -> str:
    height = info.get("height")
    ext = info.get("ext") or ""
    if info.get("vcodec") == "none":
        return f"Áudio {ext.upper()}".strip()
    return f"{height}p {ext.upper()}".strip() if height else ext.upper()


def _friendly_error(exc: Exception) -> str:
    msg = str(exc).replace("ERROR: ", "").strip()
    lower = msg.lower()
    if "sign in to confirm your age" in lower:
        return "Vídeo com restrição de idade (requer login)."
    if "private video" in lower:
        return "Vídeo privado."
    if "video unavailable" in lower:
        return "Vídeo indisponível."
    if "requested format is not available" in lower:
        return "Qualidade indisponível para este vídeo."
    if "getaddrinfo" in lower or "timed out" in lower or "connection" in lower:
        return "Falha de conexão. Verifique sua internet."
    first_line = msg.splitlines()[0] if msg else exc.__class__.__name__
    return first_line[:160]


def open_in_file_manager(path: str) -> None:
    """Abre a pasta (ou seleciona o arquivo) no gerenciador de arquivos do sistema."""
    import subprocess
    import sys

    if sys.platform.startswith("win"):
        if os.path.isfile(path):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", path] if os.path.isfile(path) else ["open", path])
    else:
        folder = path if os.path.isdir(path) else os.path.dirname(path)
        subprocess.Popen(["xdg-open", folder])
