"""Interface gráfica do YT Downloader (CustomTkinter)."""
from __future__ import annotations

import io
import os
import queue
import threading
from concurrent.futures import ThreadPoolExecutor
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image

from .downloader import (
    DEFAULT_QUALITY,
    QUALITIES,
    DownloadEvent,
    DownloadManager,
    open_in_file_manager,
)
from .channels import Channel, FavoritesStore, channel_videos, home_videos, resolve_channel
from .search import PAGE_SIZE, VideoResult, fetch_thumbnail_bytes, search_videos
from .settings import Settings

THUMB_SIZE = (192, 108)
SMALL_THUMB_SIZE = (96, 54)
ACCENT = "#E53935"
ACCENT_HOVER = "#C62828"
OK_COLOR = "#43A047"
ERR_COLOR = "#E53935"
MUTED = ("gray40", "gray65")
MENU_STYLE = dict(fg_color=("gray78", "gray28"), button_color=("gray70", "gray22"),
                  button_hover_color=("gray62", "gray18"), text_color=("gray10", "gray90"))
OUTLINE_STYLE = dict(fg_color="transparent", border_width=1, text_color=("gray20", "gray85"),
                     hover_color=("gray80", "gray25"))


class ResultCard(ctk.CTkFrame):
    """Um resultado da busca: thumbnail, título, dados e botão de download."""

    def __init__(self, master, app: "App", video: VideoResult):
        super().__init__(master, corner_radius=10)
        self.app = app
        self.video = video

        self.grid_columnconfigure(1, weight=1)

        self.thumb = ctk.CTkLabel(self, text="carregando...", width=THUMB_SIZE[0],
                                  height=THUMB_SIZE[1], fg_color=("gray80", "gray20"),
                                  corner_radius=6, text_color=MUTED)
        self.thumb.grid(row=0, column=0, rowspan=4, padx=10, pady=10, sticky="nw")

        title = ctk.CTkLabel(self, text=video.title, anchor="w", justify="left",
                             font=ctk.CTkFont(size=14, weight="bold"), wraplength=360)
        title.grid(row=0, column=1, columnspan=3, padx=(0, 10), pady=(10, 2), sticky="ew")

        line1 = " · ".join(x for x in (video.channel, video.duration_text) if x)
        line2 = " · ".join(x for x in (video.views_text, video.published_text) if x)
        for row, text in ((1, line1), (2, line2)):
            ctk.CTkLabel(self, text=text, anchor="w", text_color=MUTED, height=18,
                         font=ctk.CTkFont(size=12)).grid(row=row, column=1, columnspan=3,
                                                         padx=(0, 10), sticky="ew")

        self.quality = ctk.CTkOptionMenu(self, values=list(QUALITIES), width=170,
                                         **MENU_STYLE)
        self.quality.set(app.default_quality.get())
        self.quality.grid(row=3, column=1, padx=(0, 8), pady=(6, 10), sticky="sw")

        ctk.CTkButton(self, text="⬇  Baixar", width=110, fg_color=ACCENT,
                      hover_color=ACCENT_HOVER, command=self._download
                      ).grid(row=3, column=2, padx=(0, 10), pady=(6, 10), sticky="sw")

        app.load_thumbnail(video, THUMB_SIZE, self._set_thumb)

    def _set_thumb(self, image: ctk.CTkImage | None) -> None:
        if not self.winfo_exists():
            return
        if image:
            self.thumb.configure(image=image, text="", fg_color="transparent")
        else:
            self.thumb.configure(text="sem imagem")

    def _download(self) -> None:
        self.app.start_download(self.video, self.quality.get())


class DownloadItem(ctk.CTkFrame):
    """Um download na lista, com sua própria barra de progresso."""

    def __init__(self, master, app: "App", video: VideoResult, quality: str):
        super().__init__(master, corner_radius=10)
        self.app = app
        self.task_id: int | None = None
        self.filepath: str | None = None
        self.finished = False

        self.grid_columnconfigure(1, weight=1)

        self.thumb = ctk.CTkLabel(self, text="", width=SMALL_THUMB_SIZE[0],
                                  height=SMALL_THUMB_SIZE[1], fg_color=("gray80", "gray20"),
                                  corner_radius=6)
        self.thumb.grid(row=0, column=0, rowspan=3, padx=8, pady=8, sticky="nw")
        app.load_thumbnail(video, SMALL_THUMB_SIZE, self._set_thumb)

        ctk.CTkLabel(self, text=video.title, anchor="w", justify="left", wraplength=250,
                     font=ctk.CTkFont(size=13, weight="bold")
                     ).grid(row=0, column=1, padx=(0, 8), pady=(8, 0), sticky="ew")

        self.quality_label = ctk.CTkLabel(self, text=quality, anchor="w", text_color=MUTED,
                                          font=ctk.CTkFont(size=11))
        self.quality_label.grid(row=0, column=2, padx=(0, 8), pady=(8, 0), sticky="ne")

        self.bar = ctk.CTkProgressBar(self, height=12, progress_color=ACCENT)
        self.bar.set(0)
        self.bar.grid(row=1, column=1, columnspan=2, padx=(0, 8), pady=(6, 2), sticky="ew")

        self.status = ctk.CTkLabel(self, text="Na fila...", anchor="w", text_color=MUTED,
                                   font=ctk.CTkFont(size=12))
        self.status.grid(row=2, column=1, padx=(0, 8), pady=(0, 8), sticky="ew")

        self.action = ctk.CTkButton(self, text="Cancelar", width=84, height=26,
                                    command=self._on_action, **OUTLINE_STYLE)
        self.action.grid(row=2, column=2, padx=(0, 8), pady=(0, 8), sticky="e")

    def _set_thumb(self, image: ctk.CTkImage | None) -> None:
        if image and self.winfo_exists():
            self.thumb.configure(image=image, fg_color="transparent")

    def _on_action(self) -> None:
        if self.finished:
            if self.filepath and os.path.exists(self.filepath):
                open_in_file_manager(self.filepath)
            else:
                open_in_file_manager(self.app.settings.download_dir)
        elif self.task_id is not None:
            self.action.configure(state="disabled", text="Cancelando")
            self.app.manager.cancel(self.task_id)

    def handle(self, event: DownloadEvent) -> None:
        if self.finished:
            return
        if event.kind == "info":
            self.quality_label.configure(text=event.text)
            self.status.configure(text="Iniciando download...")
            self.bar.set(0)
        elif event.kind in ("progress", "status", "queued"):
            if event.kind == "progress" or event.progress:
                self.bar.set(event.progress)
            self.status.configure(text=event.text)
        elif event.kind == "done":
            self._finish(event.text, OK_COLOR, 1.0)
            self.filepath = event.filepath
            self.action.configure(text="Abrir", state="normal")
        elif event.kind == "error":
            self._finish("Erro: " + event.text, ERR_COLOR, None)
            self.action.configure(text="Pasta", state="normal")
        elif event.kind == "cancelled":
            self._finish("Cancelado", MUTED, None)
            self.action.configure(text="Pasta", state="normal")

    def _finish(self, text: str, color, progress: float | None) -> None:
        self.finished = True
        self.status.configure(text=text, text_color=color)
        if progress is not None:
            self.bar.set(progress)
        self.bar.configure(progress_color=color)


class App(ctk.CTk):
    def __init__(self):
        self.settings = Settings.load()
        ctk.set_appearance_mode(self.settings.appearance)
        ctk.set_default_color_theme("blue")
        super().__init__()

        self.title("YT Downloader")
        self.geometry("1200x760")
        self.minsize(980, 600)

        self._ui_queue: queue.Queue = queue.Queue()
        self._thumb_pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="thumb")
        self._thumb_cache: dict[tuple[str, tuple[int, int]], ctk.CTkImage] = {}
        self._search_generation = 0
        self._source = None  # função (start, count) -> (resultados, tem_mais)
        self._view_title = "Resultados"
        self._empty_text = ""
        self._active_view = "home"  # "home", "search" ou o id de um canal
        self.favorites = FavoritesStore()
        self._chips: dict[str, ctk.CTkButton] = {}
        self._next_start = 0  # quantos resultados da busca já foram pedidos
        self._has_more = False
        self._loading_more = False
        self._seen_ids: set[str] = set()
        self._results_footer: ctk.CTkLabel | None = None
        self._downloads: dict[int, DownloadItem] = {}

        self.manager = DownloadManager(on_event=self._ui_queue.put,
                                       max_parallel=self.settings.max_parallel)
        quality = self.settings.quality if self.settings.quality in QUALITIES else DEFAULT_QUALITY
        self.default_quality = ctk.StringVar(value=quality)
        self.download_dir = ctk.StringVar(value=self.settings.download_dir)

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(80, self._process_queue)
        self.search_entry.focus_set()
        self.show_home()

    # ------------------------------------------------------------------ layout
    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=2)
        self.grid_rowconfigure(3, weight=1)

        # Linha 1: busca
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.grid(row=0, column=0, columnspan=2, padx=16, pady=(16, 6), sticky="ew")
        top.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(top, text="▶ YT Downloader", text_color=ACCENT,
                     font=ctk.CTkFont(size=20, weight="bold")
                     ).grid(row=0, column=0, padx=(0, 16))
        self.search_entry = ctk.CTkEntry(
            top, height=38, font=ctk.CTkFont(size=14),
            placeholder_text="Pesquise um vídeo ou cole o link do YouTube...")
        self.search_entry.grid(row=0, column=1, sticky="ew")
        self.search_entry.bind("<Return>", lambda _e: self._search())
        self.search_button = ctk.CTkButton(top, text="Pesquisar", height=38, width=120,
                                           fg_color=ACCENT, hover_color=ACCENT_HOVER,
                                           command=self._search)
        self.search_button.grid(row=0, column=2, padx=(8, 0))

        # Linha 2: canais favoritos
        self._build_favorites_bar()

        # Linha 3: opções
        opts = ctk.CTkFrame(self)
        opts.grid(row=2, column=0, columnspan=2, padx=16, pady=6, sticky="ew")
        opts.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(opts, text="Salvar em:").grid(row=0, column=0, padx=(12, 6), pady=10)
        ctk.CTkEntry(opts, textvariable=self.download_dir, state="readonly"
                     ).grid(row=0, column=1, sticky="ew", pady=10)
        ctk.CTkButton(opts, text="Alterar...", width=90, command=self._choose_dir,
                      **OUTLINE_STYLE
                      ).grid(row=0, column=2, padx=(6, 0))
        ctk.CTkButton(opts, text="Abrir", width=70, **OUTLINE_STYLE,
                      command=lambda: open_in_file_manager(self.download_dir.get())
                      ).grid(row=0, column=3, padx=(6, 16))

        ctk.CTkLabel(opts, text="Qualidade padrão:").grid(row=0, column=4, padx=(0, 6))
        ctk.CTkOptionMenu(opts, values=list(QUALITIES), variable=self.default_quality,
                          width=170, command=self._on_quality_change, **MENU_STYLE
                          ).grid(row=0, column=5, padx=(0, 16))

        ctk.CTkLabel(opts, text="Simultâneos:").grid(row=0, column=6, padx=(0, 6))
        self.parallel = ctk.CTkSegmentedButton(opts, values=["1", "2", "3", "4", "5"],
                                               command=self._on_parallel_change,
                                               selected_color=ACCENT,
                                               selected_hover_color=ACCENT_HOVER)
        self.parallel.set(str(max(1, min(5, int(self.settings.max_parallel)))))
        self.parallel.grid(row=0, column=7, padx=(0, 12))

        # Coluna esquerda: resultados
        left = ctk.CTkFrame(self, fg_color="transparent")
        left.grid(row=3, column=0, padx=(16, 8), pady=(6, 6), sticky="nsew")
        left.grid_rowconfigure(1, weight=1)
        left.grid_columnconfigure(0, weight=1)
        self.results_title = ctk.CTkLabel(left, text="Resultados", anchor="w",
                                          font=ctk.CTkFont(size=16, weight="bold"))
        self.results_title.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        self.results_frame = ctk.CTkScrollableFrame(left)
        self.results_frame.grid(row=1, column=0, sticky="nsew")

        # Coluna direita: downloads
        right = ctk.CTkFrame(self, fg_color="transparent")
        right.grid(row=3, column=1, padx=(8, 16), pady=(6, 6), sticky="nsew")
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)
        self.downloads_title = ctk.CTkLabel(right, text="Downloads", anchor="w",
                                            font=ctk.CTkFont(size=16, weight="bold"))
        self.downloads_title.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ctk.CTkButton(right, text="Limpar concluídos", width=130, height=26,
                      command=self._clear_finished, **OUTLINE_STYLE
                      ).grid(row=0, column=1, sticky="e", pady=(0, 6))
        self.downloads_frame = ctk.CTkScrollableFrame(right)
        self.downloads_frame.grid(row=1, column=0, columnspan=2, sticky="nsew")

        # Barra de status
        self._status_text = status_text = ("ffmpeg encontrado: qualidades altas (1080p+) disponíveis."
                       if self.manager.has_ffmpeg else
                       "ffmpeg não encontrado: apenas qualidades com áudio e vídeo juntos "
                       "(normalmente até 360p). Instale o imageio-ffmpeg ou o ffmpeg.")
        self.statusbar = ctk.CTkLabel(self, text=status_text, anchor="w", text_color=MUTED,
                                      font=ctk.CTkFont(size=11))
        self.statusbar.grid(row=4, column=0, columnspan=2, padx=18, pady=(0, 8), sticky="ew")

    # ------------------------------------------------------------------ busca
    def _clear_results(self) -> None:
        for child in self.results_frame.winfo_children():
            child.destroy()
        self._results_footer = None

    def _show_results_message(self, text: str) -> None:
        self._clear_results()
        ctk.CTkLabel(self.results_frame, text=text, text_color=MUTED,
                     font=ctk.CTkFont(size=13)).pack(pady=40)

    def _set_footer(self, text: str) -> None:
        """Rodapé da lista: 'Carregando mais...', 'Fim dos resultados' etc."""
        if self._results_footer is None:
            self._results_footer = ctk.CTkLabel(self.results_frame, text=text,
                                                text_color=MUTED, font=ctk.CTkFont(size=12))
            self._results_footer.pack(pady=(8, 12))
        else:
            self._results_footer.configure(text=text)

    # ------------------------------------------------------------------ fontes de vídeos
    def _open_view(self, view: str, title: str, source, loading: str, empty: str) -> None:
        """Mostra uma lista de vídeos (busca, Home ou canal) carregada aos poucos."""
        self._search_generation += 1
        self._active_view = view
        self._source = source
        self._view_title = title
        self._empty_text = empty
        self._next_start = 0
        self._has_more = False
        self._loading_more = False
        self._seen_ids.clear()
        self.results_title.configure(text=title)
        self._highlight_chip()
        self._show_results_message(loading)
        self._fetch_page()

    def _search(self) -> None:
        query = self.search_entry.get().strip()
        if not query:
            return
        self.search_button.configure(state="disabled", text="Buscando...")
        self._open_view("search", "Resultados",
                        lambda start, count: search_videos(query, start, count),
                        f"Pesquisando “{query}”...", f"Nenhum vídeo encontrado para “{query}”.")

    def show_home(self) -> None:
        channels = list(self.favorites.channels)
        if not channels:
            self._search_generation += 1
            self._active_view = "home"
            self._source = None
            self._has_more = False
            self._seen_ids.clear()
            self.results_title.configure(text="🏠 Home")
            self._highlight_chip()
            self._show_results_message(
                "Nenhum canal favorito ainda.\n\nClique em “+” na barra de favoritos para "
                "adicionar canais.\nA Home vai sugerir os vídeos mais recentes deles.")
            return
        self._open_view("home", "🏠 Home · novidades dos seus canais",
                        lambda start, count: home_videos(channels, start, page_size=count),
                        "Carregando vídeos dos seus canais favoritos...",
                        "Seus canais favoritos ainda não têm vídeos.")

    def show_channel(self, channel: Channel) -> None:
        self._open_view(channel.channel_id, f"📺 {channel.name}",
                        lambda start, count: channel_videos(channel, start, count),
                        f"Carregando vídeos de {channel.name}...",
                        "Este canal não tem vídeos.")

    def _fetch_page(self) -> None:
        """Busca a próxima página em segundo plano."""
        generation, source, start = self._search_generation, self._source, self._next_start
        if source is None:
            return
        self._next_start += PAGE_SIZE
        self._loading_more = True

        def worker():
            try:
                results, has_more = source(start, PAGE_SIZE)
                self._ui_queue.put(lambda: self._add_results(generation, results, has_more))
            except Exception as exc:  # noqa: BLE001
                msg = (str(exc).replace("ERROR: ", "").splitlines() or ["erro"])[0][:200]
                self._ui_queue.put(lambda: self._search_failed(generation, msg))

        threading.Thread(target=worker, daemon=True, name="search").start()

    def _add_results(self, generation: int, results: list[VideoResult], has_more: bool) -> None:
        if generation != self._search_generation:
            return  # resultado de uma busca antiga
        first_page = not self._seen_ids
        self.search_button.configure(state="normal", text="Pesquisar")
        self._loading_more = False
        self._has_more = has_more

        new = [v for v in results if v.video_id not in self._seen_ids]
        if first_page:
            if not new:
                self._show_results_message(self._empty_text)
                return
            self._clear_results()
            self.results_frame._parent_canvas.yview_moveto(0)

        footer_text = "Role para carregar mais vídeos" if has_more else "Fim dos resultados"
        self._set_footer(footer_text)
        for video in new:
            self._seen_ids.add(video.video_id)
            ResultCard(self.results_frame, self, video).pack(fill="x", padx=4, pady=4,
                                                             before=self._results_footer)
        self.results_title.configure(text=f"{self._view_title} ({len(self._seen_ids)})")

    def _search_failed(self, generation: int, message: str) -> None:
        if generation != self._search_generation:
            return
        self.search_button.configure(state="normal", text="Pesquisar")
        self._loading_more = False
        if not self._seen_ids:
            self._show_results_message(f"Não foi possível carregar os vídeos.\n{message}")
        else:
            # Falha ao carregar mais: permite tentar de novo rolando outra vez
            self._next_start -= PAGE_SIZE
            self._set_footer("Não foi possível carregar mais. Role para tentar de novo.")
            self.after(1500, lambda: setattr(self, "_loading_more", False))
            self._loading_more = True

    def _check_scroll(self) -> None:
        """Carrega a próxima página quando a lista chega perto do fim."""
        if not self._has_more or self._loading_more or self._results_footer is None:
            return
        _top, bottom = self.results_frame._parent_canvas.yview()
        if bottom >= 0.92:
            self._set_footer("Carregando mais vídeos...")
            self._fetch_page()

    # ------------------------------------------------------------------ favoritos
    def _build_favorites_bar(self) -> None:
        bar = ctk.CTkFrame(self)
        bar.grid(row=1, column=0, columnspan=2, padx=16, pady=6, sticky="ew")
        bar.grid_columnconfigure(2, weight=1)

        self.home_button = ctk.CTkButton(bar, text="🏠 Home", width=90, height=30,
                                         command=self.show_home, **OUTLINE_STYLE)
        self.home_button.grid(row=0, column=0, padx=(10, 6), pady=8)
        ctk.CTkLabel(bar, text="Favoritos:", text_color=MUTED
                     ).grid(row=0, column=1, padx=(6, 4))

        # Os canais ficam numa faixa com rolagem horizontal
        self.chips_frame = ctk.CTkScrollableFrame(bar, orientation="horizontal", height=34,
                                                  fg_color="transparent")
        self.chips_frame.grid(row=0, column=2, sticky="ew", pady=2)
        # Esconde a barra de rolagem até ser necessária
        self.chips_frame._scrollbar.configure(height=8)

        ctk.CTkButton(bar, text="+", width=34, height=30, fg_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=18, weight="bold"),
                      command=self._ask_add_channel
                      ).grid(row=0, column=3, padx=(6, 10))
        self._refresh_chips()

    def _refresh_chips(self) -> None:
        for child in self.chips_frame.winfo_children():
            child.destroy()
        self._chips.clear()
        if not self.favorites.channels:
            ctk.CTkLabel(self.chips_frame, text="Nenhum canal favorito. Clique em + para adicionar.",
                         text_color=MUTED).pack(side="left", padx=4)
            return
        for channel in self.favorites.channels:
            chip = ctk.CTkButton(self.chips_frame, text=channel.name, height=28, width=40,
                                 corner_radius=14, command=lambda c=channel: self.show_channel(c),
                                 **OUTLINE_STYLE)
            chip.pack(side="left", padx=3)
            chip.bind("<Button-3>", lambda _e, c=channel: self._ask_remove_channel(c))
            self._chips[channel.channel_id] = chip
        ctk.CTkLabel(self.chips_frame, text="(clique direito remove)", text_color=MUTED,
                     font=ctk.CTkFont(size=11)).pack(side="left", padx=8)
        self._highlight_chip()

    def _highlight_chip(self) -> None:
        active_style = dict(fg_color=ACCENT, text_color="white", hover_color=ACCENT_HOVER)
        for channel_id, chip in self._chips.items():
            chip.configure(**(active_style if channel_id == self._active_view else OUTLINE_STYLE))
        if hasattr(self, "home_button"):
            self.home_button.configure(
                **(active_style if self._active_view == "home" else OUTLINE_STYLE))

    def _ask_add_channel(self) -> None:
        dialog = ctk.CTkInputDialog(
            title="Adicionar canal favorito",
            text="Digite o nome do canal, o @ (ex.: @MrBeast)\nou cole o link do canal:")
        text = (dialog.get_input() or "").strip()
        if not text:
            return
        self.statusbar.configure(text=f"Procurando o canal “{text}”...")

        def worker():
            try:
                channel = resolve_channel(text)
                self._ui_queue.put(lambda: self._channel_resolved(channel))
            except Exception as exc:  # noqa: BLE001
                msg = (str(exc).replace("ERROR: ", "").splitlines() or ["erro"])[0][:200]
                self._ui_queue.put(lambda: self._channel_failed(msg))

        threading.Thread(target=worker, daemon=True, name="channel").start()

    def _channel_resolved(self, channel: Channel) -> None:
        self._restore_statusbar()
        if not self.favorites.add(channel):
            messagebox.showinfo("Canal favorito", f"{channel.name} já está nos favoritos.")
            return
        self._refresh_chips()
        if self._active_view == "home":
            self.show_home()

    def _channel_failed(self, message: str) -> None:
        self._restore_statusbar()
        messagebox.showerror("Canal não encontrado", message)

    def _ask_remove_channel(self, channel: Channel) -> None:
        if not messagebox.askyesno("Remover favorito",
                                   f"Remover {channel.name} dos canais favoritos?"):
            return
        self.favorites.remove(channel.channel_id)
        self._refresh_chips()
        if self._active_view in ("home", channel.channel_id):
            self.show_home()

    def _restore_statusbar(self) -> None:
        self.statusbar.configure(text=self._status_text)

    # ------------------------------------------------------------------ thumbnails
    def load_thumbnail(self, video: VideoResult, size: tuple[int, int], callback) -> None:
        key = (video.video_id, size)
        if key in self._thumb_cache:
            callback(self._thumb_cache[key])
            return

        def worker():
            try:
                data = fetch_thumbnail_bytes(video.thumbnail_url)
                pil = Image.open(io.BytesIO(data)).convert("RGB")
                pil = pil.resize(size, Image.LANCZOS)
            except Exception:  # noqa: BLE001
                pil = None
            self._ui_queue.put(lambda: self._thumb_loaded(key, pil, size, callback))

        self._thumb_pool.submit(worker)

    def _thumb_loaded(self, key, pil, size, callback) -> None:
        image = None
        if pil is not None:
            image = ctk.CTkImage(light_image=pil, dark_image=pil, size=size)
            self._thumb_cache[key] = image
        try:
            callback(image)
        except Exception:  # noqa: BLE001 - widget pode ter sido destruído
            pass

    # ------------------------------------------------------------------ downloads
    def start_download(self, video: VideoResult, quality: str) -> None:
        directory = self.download_dir.get()
        if not os.path.isdir(directory):
            messagebox.showerror("Pasta inválida", "Escolha uma pasta de destino válida.")
            return
        item = DownloadItem(self.downloads_frame, self, video, quality)
        # Downloads mais recentes aparecem no topo
        current = [d for d in self._downloads.values() if d.winfo_exists()]
        if current:
            item.pack(fill="x", padx=4, pady=4, before=current[-1])
        else:
            item.pack(fill="x", padx=4, pady=4)
        task = self.manager.add(video.url, video.title, quality, directory)
        item.task_id = task.task_id
        self._downloads[task.task_id] = item
        self._update_downloads_title()

    def _handle_download_event(self, event: DownloadEvent) -> None:
        item = self._downloads.get(event.task_id)
        if item is None:
            return
        item.handle(event)
        if event.kind in ("done", "error", "cancelled"):
            self._update_downloads_title()

    def _update_downloads_title(self) -> None:
        active = sum(1 for d in self._downloads.values() if not d.finished)
        text = "Downloads" + (f" ({active} em andamento)" if active else "")
        self.downloads_title.configure(text=text)

    def _clear_finished(self) -> None:
        for task_id, item in list(self._downloads.items()):
            if item.finished:
                item.destroy()
                del self._downloads[task_id]

    # ------------------------------------------------------------------ opções
    def _choose_dir(self) -> None:
        folder = filedialog.askdirectory(initialdir=self.download_dir.get(),
                                         title="Escolha onde salvar os vídeos")
        if folder:
            folder = os.path.normpath(folder)
            self.download_dir.set(folder)
            self.settings.download_dir = folder
            self.settings.save()

    def _on_quality_change(self, value: str) -> None:
        self.settings.quality = value
        self.settings.save()

    def _on_parallel_change(self, value: str) -> None:
        self.settings.max_parallel = int(value)
        self.manager.set_max_parallel(int(value))
        self.settings.save()

    # ------------------------------------------------------------------ loop
    def _process_queue(self) -> None:
        try:
            for _ in range(500):
                item = self._ui_queue.get_nowait()
                if isinstance(item, DownloadEvent):
                    self._handle_download_event(item)
                else:
                    item()
        except queue.Empty:
            pass
        self._check_scroll()
        self.after(80, self._process_queue)

    def _on_close(self) -> None:
        active = sum(1 for d in self._downloads.values() if not d.finished)
        if active and not messagebox.askyesno(
                "Sair", f"Há {active} download(s) em andamento. Deseja cancelar e sair?"):
            return
        self.manager.cancel_all()
        self._thumb_pool.shutdown(wait=False, cancel_futures=True)
        self.settings.save()
        self.destroy()


def run() -> None:
    App().mainloop()
