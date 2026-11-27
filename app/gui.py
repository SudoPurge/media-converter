"""Tkinter GUI for the Media Converter app."""

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from . import config, ffmpeg, formats, converter, utils, images
from .i18n import t, LANGUAGES, LANG_ORDER

APP_TITLE = "Conversor de Mídia"


def _safe_int(val):
    try:
        return int(float(str(val).strip()))
    except (TypeError, ValueError):
        return None

STATUS_COLORS = {
    "pending": "#6b7280",
    "probing": "#2563eb",
    "converting": "#d97706",
    "done": "#16a34a",
    "error": "#dc2626",
    "cancelled": "#9ca3af",
}

STATUS_LABELS = {
    "pt": {"pending": "Pendente", "probing": "Analisando", "converting": "Convertendo",
           "done": "Concluído", "error": "Erro", "cancelled": "Cancelado"},
    "en": {"pending": "Pending", "probing": "Analyzing", "converting": "Converting",
           "done": "Done", "error": "Error", "cancelled": "Cancelled"},
    "es": {"pending": "Pendiente", "probing": "Analizando", "converting": "Convirtiendo",
           "done": "Listo", "error": "Error", "cancelled": "Cancelado"},
}


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        win_w = min(1600, max(1024, screen_w - 80))
        win_h = min(900, max(600, screen_h - 120))
        x = max(0, (screen_w - win_w) // 2)
        y = max(0, (screen_h - win_h) // 2 - 20)
        self.geometry(f"{win_w}x{win_h}+{x}+{y}")
        self.minsize(1024, 600)
        self.resizable(True, True)

        self.cfg = config.load()

        # first-run language pick
        if not self.cfg.get("app_language"):
            self._pick_language_blocking()

        self.lang = self.cfg.get("app_language", "pt") or "pt"

        from . import __version__
        self.title(f"{t('app_title', self.lang)} v{__version__}")

        # ffmpeg + real GPU encoder detection
        self.ffmpeg_path = config.find_ffmpeg(self.cfg)
        self.ffprobe_path = config.find_ffprobe(self.cfg)
        self.encoders = set()
        self.gpu_encoders = set()
        if self.ffmpeg_path:
            self.encoders = ffmpeg.list_encoders(self.ffmpeg_path)
            try:
                self.gpu_encoders = ffmpeg.detect_hw_encoders(
                    self.ffmpeg_path,
                    self.encoders & formats.GPU_ENCODERS,
                    cache_path=os.path.join(config.DATA_DIR, "hw_encoders.json"),
                )
                # Remove advertised-but-unusable hardware encoders (e.g. AMF on
                # an NVIDIA machine) so the UI only offers what really works.
                self.encoders = (self.encoders - formats.GPU_ENCODERS) | self.gpu_encoders
            except Exception:
                self.gpu_encoders = set()

        self.converter = converter.Converter()
        self.converter.on_progress = self._cb_progress
        self.converter.on_item_done = self._cb_item_done
        self.converter.on_finished = self._cb_finished
        self.converter.on_log = self._cb_log

        self._event_queue = queue.Queue()
        self._busy = False
        self._log_visible = False

        # advanced vars
        self._adv_vars = {}

        self._build_styles()
        self._build_ui()
        self._load_settings_to_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self.after(100, self._poll_events)
        self.after(300, self._post_init)

    # ---------- language pick ----------
    def _language_dialog(self, title, message, current="pt"):
        win = tk.Toplevel(self)
        win.title(title)
        win.geometry("340x220")
        win.transient(self)
        win.grab_set()
        tk.Label(win, text=message, font=("Segoe UI", 11)).pack(pady=18)
        choice = tk.StringVar(value=current)
        for code in LANG_ORDER:
            ttk.Radiobutton(win, text=LANGUAGES[code], variable=choice,
                            value=code).pack(anchor="w", padx=44)
        result = {"code": None}

        def ok():
            result["code"] = choice.get()
            win.destroy()

        ttk.Button(win, text=t("lang_pick_ok", current), command=ok).pack(pady=16)
        win.protocol("WM_DELETE_WINDOW", win.destroy)
        self.wait_window(win)
        return result["code"]

    def _pick_language_blocking(self):
        code = self._language_dialog(
            "Language / Idioma",
            "Choose your language\nEscolha o idioma\nElige tu idioma",
            "pt",
        )
        self.cfg["app_language"] = code or "pt"
        config.save(self.cfg)

    # ---------- styles ----------
    def _build_styles(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        bg = "#f5f6f8"
        card = "#ffffff"
        accent = "#2563eb"
        text = "#1f2937"
        muted = "#6b7280"
        self.configure(bg=bg)
        style.configure("TFrame", background=bg)
        style.configure("Card.TFrame", background=card)
        style.configure("TLabel", background=bg, foreground=text, font=("Segoe UI", 10))
        style.configure("Title.TLabel", background=bg, foreground=text, font=("Segoe UI", 18, "bold"))
        style.configure("Sub.TLabel", background=bg, foreground=muted, font=("Segoe UI", 10))
        style.configure("Card.TLabel", background=card, foreground=text, font=("Segoe UI", 10))
        style.configure("Muted.TLabel", background=bg, foreground=muted, font=("Segoe UI", 9))
        style.configure("TButton", font=("Segoe UI", 10), padding=6)
        style.configure("Primary.TButton", font=("Segoe UI", 10, "bold"), padding=8)
        style.configure("TCombobox", font=("Segoe UI", 10))
        style.configure("TProgressbar", thickness=8)
        style.configure("TLabelframe", background=bg)
        style.configure("TLabelframe.Label", background=bg, foreground=text, font=("Segoe UI", 10, "bold"))
        style.configure("Treeview", font=("Segoe UI", 9), rowheight=22)
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))

    # ---------- ui ----------
    def _build_ui(self):
        # header
        header = ttk.Frame(self)
        header.pack(fill="x", padx=24, pady=(20, 8))
        ttk.Label(header, text=t("app_title", self.lang), style="Title.TLabel").pack(anchor="w")
        ttk.Label(header, text=t("header_sub", self.lang), style="Sub.TLabel").pack(anchor="w", pady=(2, 0))

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, padx=24, pady=8)
        body.columnconfigure(0, weight=1, minsize=280)
        body.columnconfigure(1, weight=3, minsize=400)
        body.rowconfigure(0, weight=1)

        left = ttk.Frame(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        right = ttk.Frame(body)
        right.grid(row=0, column=1, sticky="nsew")

        self._build_left(left)
        self._build_right(right)

        # footer
        footer = ttk.Frame(self)
        footer.pack(fill="x", padx=24, pady=(4, 12))
        self._build_footer(footer)

    def _build_left(self, parent):
        # file queue
        lf = ttk.LabelFrame(parent, text=t("sec_files", self.lang))
        lf.pack(fill="both", expand=True)

        cols = ("name", "type", "status", "progress")
        self.tree = ttk.Treeview(lf, columns=cols, show="headings", selectmode="browse")
        self.tree.heading("name", text=t("col_file", self.lang))
        self.tree.heading("type", text=t("col_type", self.lang))
        self.tree.heading("status", text=t("col_status", self.lang))
        self.tree.heading("progress", text=t("col_progress", self.lang))
        self.tree.column("name", width=180, stretch=True)
        self.tree.column("type", width=60)
        self.tree.column("status", width=90)
        self.tree.column("progress", width=70)
        self.tree.pack(fill="both", expand=True, padx=6, pady=6)
        self.tree.bind("<<TreeviewSelect>>", self._on_select_file)
        self.tree.bind("<Double-1>", self._on_tree_double_click)

        btns = ttk.Frame(lf)
        btns.pack(fill="x", padx=6, pady=(0, 6))
        self.add_btn = ttk.Button(btns, text=t("add_files", self.lang), command=self._add_files)
        self.add_btn.pack(side="left", padx=2)
        self.remove_btn = ttk.Button(btns, text=t("remove", self.lang), command=self._remove_selected)
        self.remove_btn.pack(side="left", padx=2)
        self.clear_btn = ttk.Button(btns, text=t("clear", self.lang), command=self._clear_list)
        self.clear_btn.pack(side="left", padx=2)

        # file info
        info_lf = ttk.LabelFrame(parent, text=t("file_info", self.lang))
        info_lf.pack(fill="x", pady=(8, 0))
        self.info_text = tk.Text(info_lf, height=6, wrap="word", font=("Segoe UI", 9), bg="#ffffff", relief="flat")
        self.info_text.pack(fill="x", padx=6, pady=6)
        self.info_text.configure(state="disabled")

    def _build_right(self, parent):
        # mode toggle
        top = ttk.Frame(parent)
        top.pack(fill="x", pady=(0, 6))
        ttk.Label(top, text=t("sec_settings", self.lang), style="Title.TLabel" if False else "TLabel").pack(side="left")
        self.mode_var = tk.StringVar(value="basic")
        ttk.Radiobutton(top, text=t("mode_basic", self.lang), variable=self.mode_var, value="basic", command=self._toggle_mode).pack(side="right", padx=4)
        ttk.Radiobutton(top, text=t("mode_advanced", self.lang), variable=self.mode_var, value="advanced", command=self._toggle_mode).pack(side="right", padx=4)

        # container for basic/advanced (stacked)
        self.right_container = ttk.Frame(parent)
        self.right_container.pack(fill="both", expand=True)

        self.basic_frame = ttk.Frame(self.right_container)
        self.advanced_frame = ttk.Frame(self.right_container)
        self.basic_frame.pack(fill="both", expand=True)
        # advanced hidden initially

        self._build_basic(self.basic_frame)
        self._build_advanced(self.advanced_frame)

        # save settings button
        save_row = ttk.Frame(parent)
        save_row.pack(fill="x", pady=(6, 0))
        ttk.Button(save_row, text=t("save_settings", self.lang), command=self._save_settings).pack(side="right")
        ttk.Button(save_row, text=t("language", self.lang) + " ...", command=self._change_language).pack(side="right", padx=4)

    def _build_basic(self, parent):
        # format (depends on selected file)
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text=t("format", self.lang)).pack(side="left")
        self.format_var = tk.StringVar()
        self.format_combo = ttk.Combobox(row, textvariable=self.format_var, state="readonly", width=22)
        self.format_combo.pack(side="left", padx=6)
        self.format_combo.bind("<<ComboboxSelected>>", self._on_format_change)

        row = ttk.Frame(parent)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text=t("quality", self.lang)).pack(side="left")
        self.quality_var = tk.StringVar(value=self.cfg.get("last_quality", "Recomendado"))
        self.quality_combo = ttk.Combobox(row, textvariable=self.quality_var, state="readonly", width=22,
                                         values=config.QUALITY_ORDER)
        self.quality_combo.pack(side="left", padx=6)
        self.quality_var.trace_add("write", lambda *a: self._apply_preset_to_scale_fps())

        # codec selectors (basic)
        self.video_codec_basic_frame = ttk.Frame(parent)
        self.video_codec_basic_frame.pack(fill="x", pady=4)
        ttk.Label(self.video_codec_basic_frame, text=t("codec_video", self.lang)).pack(side="left")
        self.basic_video_codec_var = tk.StringVar()
        self.basic_video_codec_combo = ttk.Combobox(self.video_codec_basic_frame, textvariable=self.basic_video_codec_var, state="readonly", width=28)
        self.basic_video_codec_combo.pack(side="left", padx=6)

        self.audio_codec_basic_frame = ttk.Frame(parent)
        self.audio_codec_basic_frame.pack(fill="x", pady=4)
        ttk.Label(self.audio_codec_basic_frame, text=t("codec_audio", self.lang)).pack(side="left")
        self.basic_audio_codec_var = tk.StringVar()
        self.basic_audio_codec_combo = ttk.Combobox(self.audio_codec_basic_frame, textvariable=self.basic_audio_codec_var, state="readonly", width=28)
        self.basic_audio_codec_combo.pack(side="left", padx=6)

        # resolution & fps (easy mode) - only relevant for video
        self.resfps_basic_frame = ttk.Frame(parent)
        self.resfps_basic_frame.pack(fill="x", pady=4)
        row = self.resfps_basic_frame
        ttk.Label(row, text=t("resolution", self.lang)).pack(side="left")
        self.basic_scale_var = tk.StringVar(value="original")
        self.basic_scale_combo = ttk.Combobox(row, textvariable=self.basic_scale_var, state="readonly", width=14,
                                             values=formats.SCALE_OPTIONS)
        self.basic_scale_combo.pack(side="left", padx=6)
        ttk.Label(row, text=t("fps", self.lang)).pack(side="left", padx=(12, 0))
        self.basic_fps_var = tk.StringVar(value="original")
        self.basic_fps_combo = ttk.Combobox(row, textvariable=self.basic_fps_var, state="readonly", width=14,
                                           values=formats.FPS_OPTIONS)
        self.basic_fps_combo.pack(side="left", padx=6)

        row = ttk.Frame(parent)
        row.pack(fill="x", pady=4)
        self.gpu_row = row
        self.use_gpu_var = tk.BooleanVar(value=self.cfg.get("use_gpu", True))
        ttk.Checkbutton(row, text=t("use_gpu", self.lang), variable=self.use_gpu_var).pack(side="left")
        self.use_gpu_var.trace_add("write", lambda *a: self._refresh_basic_codecs())
        row2 = ttk.Frame(parent)
        row2.pack(fill="x", pady=4)
        self.sound_var = tk.BooleanVar(value=self.cfg.get("sound_on_finish", True))
        ttk.Checkbutton(row2, text=t("sound_on_finish", self.lang), variable=self.sound_var).pack(side="left")

        # output dir
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text=t("output_dir", self.lang)).pack(side="left")
        self.outdir_var = tk.StringVar(value=self.cfg.get("output_dir", ""))
        self.outdir_entry = ttk.Entry(row, textvariable=self.outdir_var, width=40)
        self.outdir_entry.pack(side="left", padx=6, fill="x", expand=True)
        ttk.Button(row, text=t("choose_dir", self.lang), command=self._choose_outdir).pack(side="left")

        row = ttk.Frame(parent)
        row.pack(fill="x", pady=4)
        self.overwrite_var = tk.BooleanVar(value=self.cfg.get("overwrite", False))
        ttk.Checkbutton(row, text=t("overwrite", self.lang), variable=self.overwrite_var).pack(side="left")
        ttk.Label(row, text=t("suffix", self.lang)).pack(side="left", padx=(12, 0))
        self.suffix_var = tk.StringVar(value=self.cfg.get("suffix", "_converted"))
        ttk.Entry(row, textvariable=self.suffix_var, width=14).pack(side="left", padx=6)
        ttk.Label(row, text=t("threads", self.lang)).pack(side="left", padx=(12, 0))
        self.threads_var = tk.StringVar(value=str(self.cfg.get("threads", 2)))
        ttk.Spinbox(row, from_=1, to=8, textvariable=self.threads_var, width=5).pack(side="left", padx=6)
        self.keepstruct_var = tk.BooleanVar(value=self.cfg.get("keep_structure", False))
        ttk.Checkbutton(row, text=t("keep_structure", self.lang), variable=self.keepstruct_var).pack(side="left", padx=(12, 0))

        # image-specific (always visible small section)
        sec = ttk.LabelFrame(parent, text=t("sec_image", self.lang))
        sec.pack(fill="x", pady=(8, 4))
        self.image_basic_frame = sec
        row = ttk.Frame(sec)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text=t("image_format", self.lang)).pack(side="left")
        # reuse format_var so it stays in sync with the top combo
        self.image_format_basic_combo = ttk.Combobox(row, textvariable=self.format_var, state="readonly", width=14,
                                                     values=[f["name"] for f in formats.IMAGE_FORMATS])
        self.image_format_basic_combo.pack(side="left", padx=6)
        self.image_format_basic_combo.bind("<<ComboboxSelected>>", self._on_format_change)
        row = ttk.Frame(sec)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text=t("image_quality", self.lang)).pack(side="left")
        self.img_quality_var = tk.StringVar(value="85")
        ttk.Spinbox(row, from_=1, to=100, textvariable=self.img_quality_var, width=6).pack(side="left", padx=6)
        ttk.Label(row, text=t("image_resize", self.lang)).pack(side="left", padx=(12, 0))
        self.img_resize_var = tk.StringVar(value="1.0")
        ttk.Entry(row, textvariable=self.img_resize_var, width=8).pack(side="left", padx=6)
        self.remove_meta_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text=t("remove_metadata", self.lang), variable=self.remove_meta_var).pack(side="left", padx=6)
        self.optimize_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(row, text=t("optimize_hint", self.lang), variable=self.optimize_var).pack(side="left", padx=6)
        self.progressive_var = tk.BooleanVar(value=False)
        self.progressive_check = ttk.Checkbutton(row, text=t("progressive_hint", self.lang), variable=self.progressive_var)
        self.progressive_check.pack(side="left", padx=6)

    def _build_advanced(self, parent):
        # scrollable
        canvas = tk.Canvas(parent, highlightthickness=0)
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        self.adv_inner = ttk.Frame(canvas)
        self.adv_inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=self.adv_inner, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        f = self.adv_inner

        # Video section
        vs = ttk.LabelFrame(f, text=t("sec_video", self.lang))
        vs.pack(fill="x", pady=6, padx=4)
        self.video_adv_frame = vs
        self._adv_row(vs, "video_codec", t("codec_video", self.lang), "combo", [])
        self._adv_row(vs, "container_override", t("container", self.lang), "combo", formats.VIDEO_CONTAINER_KEYS)
        self._adv_row(vs, "scale", t("resolution", self.lang), "combo", formats.SCALE_OPTIONS)
        self._adv_row(vs, "custom_width", t("custom_width", self.lang), "entry", None)
        self._adv_row(vs, "custom_height", t("custom_height", self.lang), "entry", None)
        self._adv_row(vs, "fps", t("fps", self.lang), "combo", formats.FPS_OPTIONS)
        self._adv_row(vs, "custom_fps", t("custom_fps", self.lang), "entry", None)
        self._adv_row(vs, "bitrate_mode", t("bitrate_mode", self.lang), "combo", [t("use_crf", self.lang), t("use_bitrate", self.lang)])
        self._adv_row(vs, "crf", t("crf", self.lang), "spin", (0, 51))
        self._adv_row(vs, "video_bitrate", t("video_bitrate", self.lang) + " (kbps)", "combo", formats.VIDEO_BITRATE_OPTIONS)
        self._adv_row(vs, "preset", t("preset_speed", self.lang), "combo", formats.VIDEO_PRESET_OPTIONS)
        self._adv_row(vs, "profile", t("profile", self.lang), "combo", formats.X264_PROFILES)
        self._adv_row(vs, "pix_fmt", t("pixel_format", self.lang), "combo", formats.PIXEL_FORMATS)
        self._adv_check(vs, "deinterlace", t("deinterlace", self.lang))
        self._adv_check(vs, "remove_audio", t("remove_audio", self.lang))
        self._adv_check(vs, "faststart", t("faststart", self.lang))
        self._adv_check(vs, "use_gpu", t("use_gpu", self.lang))

        # Audio section
        aus = ttk.LabelFrame(f, text=t("sec_audio", self.lang))
        aus.pack(fill="x", pady=6, padx=4)
        self.audio_adv_frame = aus
        row = ttk.Frame(aus)
        row.pack(fill="x", pady=2)
        self.audio_adv_format_row = row
        ttk.Label(row, text=t("format", self.lang), width=22).pack(side="left")
        self.adv_audio_format_var = tk.StringVar()
        self.adv_audio_format_combo = ttk.Combobox(row, textvariable=self.adv_audio_format_var, state="readonly", width=20,
                                                   values=[formats.AUDIO_FORMATS[k]["name"] for k in formats.AUDIO_FORMAT_KEYS])
        self.adv_audio_format_combo.pack(side="left", padx=4)
        self.adv_audio_format_combo.bind("<<ComboboxSelected>>", lambda e: self._on_adv_audio_format_change())
        self._adv_row(aus, "audio_codec", t("codec_audio", self.lang), "combo", [])
        self._adv_row(aus, "audio_bitrate", t("audio_bitrate", self.lang) + " (kbps)", "combo", formats.AUDIO_BITRATE_OPTIONS)
        self._adv_row(aus, "sample_rate", t("sample_rate", self.lang), "combo", formats.SAMPLE_RATE_OPTIONS)
        self._adv_row(aus, "channels", t("audio_channels", self.lang), "combo", formats.CHANNEL_OPTIONS)
        self._adv_check(aus, "normalize", t("normalize", self.lang))
        self._adv_row(aus, "fadein", t("fadein", self.lang), "entry", None)
        self._adv_row(aus, "fadeout", t("fadeout", self.lang), "entry", None)
        self._adv_check(aus, "vbr", t("vbr", self.lang))

        # Image section (advanced)
        ims = ttk.LabelFrame(f, text=t("sec_image", self.lang))
        ims.pack(fill="x", pady=6, padx=4)
        self.image_adv_frame = ims
        # image format selector in advanced
        row = ttk.Frame(ims)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text=t("image_format", self.lang), width=22).pack(side="left")
        self.adv_image_format_var = tk.StringVar()
        self.adv_image_format_combo = ttk.Combobox(row, textvariable=self.adv_image_format_var, state="readonly", width=20,
                                                   values=[f["name"] for f in formats.IMAGE_FORMATS])
        self.adv_image_format_combo.pack(side="left", padx=4)
        self.adv_image_format_combo.bind("<<ComboboxSelected>>", lambda e: self._on_adv_image_format_change())
        self._adv_row(ims, "image_quality", t("image_quality", self.lang), "spin", (1, 100))
        self._adv_row(ims, "image_resize", t("image_resize", self.lang), "entry", None)
        self._adv_check(ims, "remove_metadata", t("remove_metadata", self.lang))
        self._adv_check(ims, "optimize", t("optimize", self.lang))
        self._adv_check(ims, "progressive", t("progressive", self.lang))

        # refresh video codecs when container changes
        if "container_override" in self._adv_vars:
            cb = self._adv_vars["container_override"][1]
            cb.bind("<<ComboboxSelected>>", lambda e: self._on_adv_container_change())
        # show custom width/height only when needed
        for key in ("scale", "fps"):
            if key in self._adv_vars:
                self._adv_vars[key][1].bind("<<ComboboxSelected>>", lambda e: self._toggle_custom_rows())
        # refresh codecs when use_gpu toggled
        if "use_gpu" in self._adv_vars:
            var = self._adv_vars["use_gpu"][0]
            var.trace_add("write", lambda *a: self._refresh_advanced_codecs())
        # toggle crf/bitrate fields based on bitrate mode
        if "bitrate_mode" in self._adv_vars:
            cb = self._adv_vars["bitrate_mode"][1]
            cb.bind("<<ComboboxSelected>>", lambda e: self._toggle_bitrate_mode())
        # toggle profile row based on selected codec
        if "video_codec" in self._adv_vars:
            cb = self._adv_vars["video_codec"][1]
            cb.bind("<<ComboboxSelected>>", lambda e: self._toggle_profile_visibility())
        self._toggle_profile_visibility()
        # make bitrate fields editable (allow custom values)
        for k in ("video_bitrate", "audio_bitrate"):
            if k in self._adv_vars:
                cb = self._adv_vars[k][1]
                try:
                    cb.configure(state="normal")
                except Exception:
                    pass
        # populate codec combos after encoders known
        self._refresh_advanced_codecs()
        self._toggle_bitrate_mode()
        self._toggle_custom_rows()

    def _adv_row(self, parent, key, label, kind, values):
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=2)
        if not hasattr(self, "_adv_rows"):
            self._adv_rows = {}
        self._adv_rows[key] = row
        ttk.Label(row, text=label, width=22).pack(side="left")
        if kind == "combo":
            var = tk.StringVar()
            cb = ttk.Combobox(row, textvariable=var, state="readonly", width=20, values=values or [])
            cb.pack(side="left", padx=4)
            self._adv_vars[key] = (var, cb, "combo")
        elif kind == "entry":
            var = tk.StringVar()
            en = ttk.Entry(row, textvariable=var, width=12)
            en.pack(side="left", padx=4)
            self._adv_vars[key] = (var, en, "entry")
        elif kind == "spin":
            var = tk.StringVar()
            lo, hi = values
            sp = ttk.Spinbox(row, from_=lo, to=hi, textvariable=var, width=8)
            sp.pack(side="left", padx=4)
            self._adv_vars[key] = (var, sp, "spin")
        # defaults
        self._set_adv_default(key)

    def _adv_check(self, parent, key, label):
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=2)
        if not hasattr(self, "_adv_rows"):
            self._adv_rows = {}
        self._adv_rows[key] = row
        var = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text=label, variable=var).pack(side="left", padx=(0, 0))
        self._adv_vars[key] = (var, None, "check")
        self._set_adv_default(key)

    def _set_adv_default(self, key):
        adv = self.cfg.get("advanced", {}) or {}
        var = self._adv_vars[key][0]
        kind = self._adv_vars[key][2]
        if key in adv:
            v = adv[key]
            if kind == "check":
                var.set(bool(v))
            else:
                var.set(str(v) if v is not None else "")
            return
        # built-in defaults
        defaults = {
            "scale": "original", "custom_width": "", "custom_height": "",
            "fps": "original", "custom_fps": "", "bitrate_mode": t("use_crf", self.lang),
            "crf": "23", "video_bitrate": "4M", "preset": "medium",
            "profile": "high", "pix_fmt": "yuv420p", "deinterlace": False,
            "remove_audio": False, "faststart": True,
            "audio_bitrate": "128k", "sample_rate": "original", "channels": "original",
            "normalize": False, "fadein": "0", "fadeout": "0", "vbr": False,
            "image_quality": "85", "image_resize": "1.0",
            "remove_metadata": False, "optimize": True, "progressive": False,
        }
        if key in defaults:
            v = defaults[key]
            if kind == "check":
                var.set(bool(v))
            else:
                var.set(str(v))

    def _refresh_advanced_codecs(self):
        gpu_flag = True
        if "use_gpu" in self._adv_vars:
            gpu_flag = bool(self._adv_vars["use_gpu"][0].get())

        # container combo values first (video codec list depends on it)
        if "container_override" in self._adv_vars:
            var, cb, _ = self._adv_vars["container_override"]
            cb["values"] = [formats.VIDEO_CONTAINERS[k]["name"] for k in formats.VIDEO_CONTAINER_KEYS]
            if not var.get():
                default = self.cfg.get("last_format", {}).get("video", "mp4")
                var.set(formats.VIDEO_CONTAINERS.get(default, formats.VIDEO_CONTAINERS["mp4"])["name"])

        # video codec combo
        if "video_codec" in self._adv_vars:
            var, cb, _ = self._adv_vars["video_codec"]
            # determine container from override or default
            ov = self._adv_vars.get("container_override", (None, None, None))[0]
            raw = (ov.get() if ov else None) or self.cfg.get("last_format", {}).get("video", "mp4")
            cont = self._container_key_from_display(raw)
            avail = formats.container_video_codecs(cont, self.encoders)
            if not avail:
                allc = formats.VIDEO_CONTAINERS.get(cont, {}).get("video_codecs", [])
                avail = [c for c in allc if c in self.encoders] or allc
            if not gpu_flag:
                avail = [c for c in avail if not formats.is_gpu_codec(c)]
            else:
                gpu_c = [c for c in avail if formats.is_gpu_codec(c)]
                cpu_c = [c for c in avail if c not in gpu_c]
                avail = gpu_c + cpu_c
            display_vals = [formats.CODEC_DISPLAY.get(c, c) for c in avail]
            cb["values"] = display_vals
            # store mapping; display -> key on read
            self._video_codec_keys = avail
            if display_vals and var.get() not in display_vals:
                var.set(display_vals[0])

        # audio codec combo (depends on the selected file type / container)
        if "audio_codec" in self._adv_vars:
            var, cb, _ = self._adv_vars["audio_codec"]
            mtype = self._selected_media_type()
            avail = []
            if mtype == "video":
                ov = self._adv_vars.get("container_override", (None, None, None))[0]
                raw = (ov.get() if ov else None) or self.cfg.get("last_format", {}).get("video", "mp4")
                cont = self._container_key_from_display(raw)
                avail = formats.container_audio_codecs(cont, self.encoders)
                if not avail:
                    avail = formats.VIDEO_CONTAINERS.get(cont, {}).get("audio_codecs", [])
            elif mtype == "audio":
                fmt_key = self._audio_format_key_from_display(
                    self.adv_audio_format_var.get() if hasattr(self, "adv_audio_format_var") else "")
                avail = formats.audio_format_codecs(fmt_key, self.encoders)
                if not avail:
                    avail = formats.AUDIO_FORMATS.get(fmt_key, {}).get("codecs", [])
            else:
                # no file selected: show the union of every audio codec
                all_audio = []
                for f in formats.AUDIO_FORMATS.values():
                    for c in f.get("codecs", []):
                        if c not in all_audio:
                            all_audio.append(c)
                avail = [c for c in all_audio if c in self.encoders] if self.encoders else all_audio
                if not avail:
                    avail = all_audio
            display_vals = [formats.CODEC_DISPLAY.get(c, c) for c in avail]
            cb["values"] = display_vals
            self._audio_codec_keys = avail
            if display_vals and var.get() not in display_vals:
                var.set(display_vals[0])

        try:
            self._toggle_profile_visibility()
        except Exception:
            pass
        try:
            self._toggle_custom_rows()
        except Exception:
            pass

    def _container_key_from_display(self, display):
        for k in formats.VIDEO_CONTAINER_KEYS:
            if formats.VIDEO_CONTAINERS[k]["name"] == display:
                return k
        # maybe key itself
        if display in formats.VIDEO_CONTAINERS:
            return display
        return self.cfg.get("last_format", {}).get("video", "mp4")

    def _audio_format_key_from_display(self, display):
        for k in formats.AUDIO_FORMAT_KEYS:
            if formats.AUDIO_FORMATS[k]["name"] == display:
                return k
        if display in formats.AUDIO_FORMATS:
            return display
        return self.cfg.get("last_format", {}).get("audio", "mp3")

    def _codec_key_from_display(self, display, keys):
        for k in keys:
            if formats.CODEC_DISPLAY.get(k, k) == display:
                return k
        if display in keys:
            return display
        return keys[0] if keys else None

    # ---------- footer ----------
    def _build_footer(self, parent):
        prog_row = ttk.Frame(parent)
        prog_row.pack(fill="x", pady=2)
        self.progress = ttk.Progressbar(prog_row, mode="determinate", maximum=100)
        self.progress.pack(side="left", fill="x", expand=True)
        self.status_label = ttk.Label(prog_row, text=t("status_ready", self.lang), style="Muted.TLabel")
        self.status_label.pack(side="left", padx=8)

        btn_row = ttk.Frame(parent)
        btn_row.pack(fill="x", pady=4)
        self.convert_btn = ttk.Button(btn_row, text=t("convert", self.lang), style="Primary.TButton", command=self._start_conversion)
        self.convert_btn.pack(side="left")
        self.cancel_btn = ttk.Button(btn_row, text=t("cancel", self.lang), command=self._cancel_conversion, state="disabled")
        self.cancel_btn.pack(side="left", padx=6)
        self.log_btn = ttk.Button(btn_row, text=t("show_log", self.lang), command=self._toggle_log)
        self.log_btn.pack(side="right")
        open_btn = ttk.Button(btn_row, text=t("open_output", self.lang), command=self._open_output)
        open_btn.pack(side="right", padx=4)

        self.log_frame = ttk.LabelFrame(parent, text=t("log", self.lang))
        # hidden initially
        self.log_text = tk.Text(self.log_frame, height=8, wrap="word", font=("Consolas", 9), bg="#1f2937", fg="#e5e7eb")
        self.log_text.pack(fill="both", expand=True, padx=6, pady=6)
        self.log_text.configure(state="disabled")

    # ---------- mode toggle ----------
    def _toggle_mode(self):
        if self.mode_var.get() == "advanced":
            self.basic_frame.pack_forget()
            self.advanced_frame.pack(fill="both", expand=True)
        else:
            self.advanced_frame.pack_forget()
            self.basic_frame.pack(fill="both", expand=True)
        self.cfg["advanced_mode"] = (self.mode_var.get() == "advanced")
        config.save(self.cfg)

    # ---------- file ops ----------
    def _add_files(self):
        if self.converter.is_running():
            return
        paths = filedialog.askopenfilenames(title=t("select_files", self.lang))
        if not paths:
            return
        jobs = self.converter.add_files(list(paths))
        for j in jobs:
            self._insert_job_row(j)
        # auto-select first file
        children = self.tree.get_children()
        if children and not self.tree.selection():
            self.tree.selection_set(children[0])
            self.tree.focus(children[0])
        self._on_select_file()

    def _status_label(self, status):
        return STATUS_LABELS.get(self.lang, STATUS_LABELS["pt"]).get(status, status)

    def _insert_job_row(self, job):
        self.tree.insert("", "end", iid=job.id, values=(os.path.basename(job.input_path), job.media_type or "?", self._status_label(job.status), "0%"))

    def _remove_selected(self):
        if self.converter.is_running():
            return
        sel = self.tree.selection()
        if not sel:
            return
        jid = sel[0]
        self.converter.remove(jid)
        self.tree.delete(jid)
        children = self.tree.get_children()
        if children:
            self.tree.selection_set(children[0])
            self.tree.focus(children[0])
            self._on_select_file()
        else:
            self._clear_info()
            self._update_layout_for_type(None)

    def _clear_list(self):
        if self.converter.is_running():
            return
        self.converter.clear()
        for item in self.tree.get_children():
            self.tree.delete(item)
        self._clear_info()
        self._update_layout_for_type(None)

    def _on_select_file(self, _evt=None):
        self._refresh_info_for_selection()
        self._refresh_format_combo()
        self._update_layout_for_type(self._selected_media_type())

    def _refresh_info_for_selection(self):
        sel = self.tree.selection()
        if not sel:
            self._set_info_text("")
            return
        jid = sel[0]
        job = None
        for j in self.converter.get_jobs():
            if j.id == jid:
                job = j
                break
        if job is None:
            self._set_info_text("")
            return
        info = job.info
        if info is None:
            # probe
            if job.media_type in ("video", "audio"):
                info = ffmpeg.probe(self.ffprobe_path, job.input_path)
            else:
                info = images.probe(job.input_path)
            job.info = info
        lines = []
        lines.append(os.path.basename(job.input_path))
        try:
            lines.append(f"{t('size', self.lang)}: {utils.human_size(os.path.getsize(job.input_path))}")
        except OSError:
            pass
        if job.media_type == "image":
            if info:
                lines.append(f"{t('resolution', self.lang)}: {info.get('width')}x{info.get('height')}")
                lines.append(f"Format: {info.get('format')}  Mode: {info.get('mode')}")
        elif job.media_type in ("video", "audio"):
            if info:
                lines.append(f"{t('duration', self.lang)}: {utils.human_duration(info.get('duration'))}")
                v = info.get("video")
                if v:
                    lines.append(f"{t('resolution', self.lang)}: {v.get('width')}x{v.get('height')}")
                    lines.append(f"Video codec: {v.get('codec_name')}")
                a = info.get("audio")
                if a:
                    lines.append(f"Audio codec: {a.get('codec_name')}  SR: {a.get('sample_rate')}  Ch: {a.get('channels')}")
        self._set_info_text("\n".join(lines))

    def _set_info_text(self, text):
        self.info_text.configure(state="normal")
        self.info_text.delete("1.0", "end")
        self.info_text.insert("1.0", text)
        self.info_text.configure(state="disabled")

    def _clear_info(self):
        self._set_info_text("")

    def _refresh_format_combo(self):
        sel = self.tree.selection()
        if not sel:
            self.format_combo["values"] = []
            return
        jid = sel[0]
        job = None
        for j in self.converter.get_jobs():
            if j.id == jid:
                job = j
                break
        if job is None:
            return
        mt = job.media_type
        if mt == "image":
            vals = [f["name"] for f in formats.IMAGE_FORMATS]
            cur_key = self.cfg.get("image_format") or self.cfg.get("last_format", {}).get("image", "jpg")
            cur_name = None
            for f in formats.IMAGE_FORMATS:
                if f["key"] == cur_key:
                    cur_name = f["name"]
            if cur_name is None and formats.IMAGE_FORMATS:
                cur_name = formats.IMAGE_FORMATS[0]["name"]
        elif mt == "video":
            vals = [formats.VIDEO_CONTAINERS[k]["name"] for k in formats.VIDEO_CONTAINER_KEYS]
            cur_key = self.cfg.get("video_container") or self.cfg.get("last_format", {}).get("video", "mp4")
            cur_name = formats.VIDEO_CONTAINERS.get(cur_key, {}).get("name")
            if cur_name is None and formats.VIDEO_CONTAINER_KEYS:
                cur_name = formats.VIDEO_CONTAINERS[formats.VIDEO_CONTAINER_KEYS[0]]["name"]
        elif mt == "audio":
            vals = [formats.AUDIO_FORMATS[k]["name"] for k in formats.AUDIO_FORMAT_KEYS]
            cur_key = self.cfg.get("audio_format") or self.cfg.get("last_format", {}).get("audio", "mp3")
            cur_name = formats.AUDIO_FORMATS.get(cur_key, {}).get("name")
            if cur_name is None and formats.AUDIO_FORMAT_KEYS:
                cur_name = formats.AUDIO_FORMATS[formats.AUDIO_FORMAT_KEYS[0]]["name"]
        else:
            vals = []
            cur_name = None
        self.format_combo["values"] = vals
        if cur_name:
            self.format_var.set(cur_name)
        # keep advanced selectors in sync with the selected file type
        if mt == "image" and hasattr(self, "adv_image_format_var"):
            self.adv_image_format_var.set(cur_name)
        elif mt == "audio" and hasattr(self, "adv_audio_format_var"):
            self.adv_audio_format_var.set(cur_name)
        elif mt == "video" and "container_override" in self._adv_vars:
            self._adv_vars["container_override"][0].set(cur_name)
        # refresh codecs + progressive state
        try:
            self._refresh_basic_codecs()
        except Exception:
            pass
        try:
            self._refresh_advanced_codecs()
        except Exception:
            pass
        try:
            self._toggle_progressive_state()
        except Exception:
            pass

    def _selected_media_type(self):
        sel = self.tree.selection()
        if not sel:
            return None
        jid = sel[0]
        for j in self.converter.get_jobs():
            if j.id == jid:
                return j.media_type
        return None

    def _update_layout_for_type(self, mtype):
        # basic image section (always last in the basic panel)
        if hasattr(self, "image_basic_frame"):
            if mtype in (None, "image"):
                self.image_basic_frame.pack(fill="x", pady=(8, 4))
            else:
                self.image_basic_frame.pack_forget()
        # basic codec/resolution sections, always before the GPU row
        anchor = getattr(self, "gpu_row", None)
        specs = [
            ("video_codec_basic_frame", mtype in (None, "video")),
            ("audio_codec_basic_frame", mtype in (None, "audio", "video")),
            ("resfps_basic_frame", mtype in (None, "video")),
        ]
        for attr, visible in specs:
            frame = getattr(self, attr, None)
            if frame is None:
                continue
            if visible:
                kwargs = {"fill": "x", "pady": 4}
                if anchor is not None:
                    kwargs["before"] = anchor
                frame.pack(**kwargs)
            else:
                frame.pack_forget()
        # advanced sections: forget and re-pack in a stable order
        if hasattr(self, "video_adv_frame"):
            show_video = mtype in (None, "video")
            show_audio = mtype in (None, "audio", "video")
            show_image = mtype in (None, "image")
            for frame in (self.video_adv_frame, self.audio_adv_frame, self.image_adv_frame):
                frame.pack_forget()
            if show_video:
                self.video_adv_frame.pack(fill="x", pady=6, padx=4)
            if show_audio:
                self.audio_adv_frame.pack(fill="x", pady=6, padx=4)
            if show_image:
                self.image_adv_frame.pack(fill="x", pady=6, padx=4)
            if hasattr(self, "audio_adv_format_row"):
                if mtype in (None, "audio"):
                    before = self._adv_rows.get("audio_codec")
                    kwargs = {"fill": "x", "pady": 2}
                    if before is not None:
                        kwargs["before"] = before
                    self.audio_adv_format_row.pack(**kwargs)
                else:
                    self.audio_adv_format_row.pack_forget()
        try:
            self._refresh_advanced_codecs()
        except Exception:
            pass

    def _toggle_progressive_state(self):
        if not hasattr(self, "progressive_check"):
            return
        name = self.format_var.get().upper()
        is_jpeg = name in ("JPEG", "JPG")
        try:
            self.progressive_check.configure(state=("normal" if is_jpeg else "disabled"))
        except Exception:
            pass
        if not is_jpeg:
            self.progressive_var.set(False)

    def _apply_preset_to_scale_fps(self):
        name = self.quality_var.get()
        p = config.QUALITY_PRESETS.get(name)
        if not p:
            return
        v = p.get("video", {})
        sc = v.get("scale", "original")
        fps = v.get("fps", "original")
        if sc is not None:
            self.basic_scale_var.set(str(sc))
        if fps is not None:
            self.basic_fps_var.set(str(fps))
        img = p.get("image", {})
        if img.get("quality") is not None:
            self.img_quality_var.set(str(img["quality"]))
        if img.get("resize") is not None:
            self.img_resize_var.set(str(img["resize"]))

    def _toggle_profile_visibility(self):
        if "video_codec" not in self._adv_vars or "profile" not in self._adv_rows:
            return
        codec = str(self._adv_vars["video_codec"][0].get()).lower()
        show = ("264" in codec) or ("h264" in codec)
        row = self._adv_rows["profile"]
        if show:
            row.pack(fill="x", pady=2)
        else:
            row.pack_forget()

    def _toggle_bitrate_mode(self):
        if "bitrate_mode" not in self._adv_vars:
            return
        mode = str(self._adv_vars["bitrate_mode"][0].get()).lower()
        cbr = "bitrate" in mode
        # show crf row only when CRF mode
        crf_row = self._adv_rows.get("crf")
        br_row = self._adv_rows.get("video_bitrate")
        if crf_row is not None:
            if cbr:
                crf_row.pack_forget()
            else:
                crf_row.pack(fill="x", pady=2)
        if br_row is not None:
            if cbr:
                br_row.pack(fill="x", pady=2)
            else:
                br_row.pack_forget()

    def _toggle_custom_rows(self):
        if "scale" in self._adv_vars:
            custom = str(self._adv_vars["scale"][0].get()).lower() == "custom"
            fps_row = self._adv_rows.get("fps")
            for key in ("custom_width", "custom_height"):
                row = self._adv_rows.get(key)
                if row is not None:
                    if custom:
                        row.pack(fill="x", pady=2, before=fps_row)
                    else:
                        row.pack_forget()
        if "fps" in self._adv_vars:
            custom = str(self._adv_vars["fps"][0].get()).lower() == "custom"
            row = self._adv_rows.get("custom_fps")
            if row is not None:
                if custom:
                    row.pack(fill="x", pady=2, before=self._adv_rows.get("bitrate_mode"))
                else:
                    row.pack_forget()

    def _on_adv_container_change(self):
        if "container_override" not in self._adv_vars:
            return
        name = self._adv_vars["container_override"][0].get()
        key = self._container_key_from_display(name)
        self.cfg["video_container"] = key
        self.cfg.setdefault("last_format", {})["video"] = key
        config.save(self.cfg)
        self._refresh_advanced_codecs()

    def _on_adv_image_format_change(self):
        if not hasattr(self, "adv_image_format_var"):
            return
        name = self.adv_image_format_var.get()
        for f in formats.IMAGE_FORMATS:
            if f["name"] == name:
                self.cfg["image_format"] = f["key"]
                self.cfg.setdefault("last_format", {})["image"] = f["key"]
                break
        config.save(self.cfg)
        if self._selected_media_type() == "image":
            self.format_var.set(name)
            self._on_format_change()

    def _on_adv_audio_format_change(self):
        if not hasattr(self, "adv_audio_format_var"):
            return
        name = self.adv_audio_format_var.get()
        for k in formats.AUDIO_FORMAT_KEYS:
            if formats.AUDIO_FORMATS[k]["name"] == name:
                self.cfg["audio_format"] = k
                self.cfg.setdefault("last_format", {})["audio"] = k
                break
        config.save(self.cfg)
        if self._selected_media_type() == "audio":
            self.format_var.set(name)
            self._on_format_change()
        else:
            self._refresh_advanced_codecs()

    def _refresh_basic_codecs(self):
        mtype = self._selected_media_type()
        # video codec
        if hasattr(self, "basic_video_codec_combo"):
            if mtype in (None, "video"):
                cont_raw = self.format_var.get()
                # if image format selected, skip
                cont = self._container_key_from_display(cont_raw)
                if cont not in formats.VIDEO_CONTAINERS:
                    cont = self.cfg.get("video_container") or self.cfg.get("last_format", {}).get("video", "mp4")
                avail = formats.container_video_codecs(cont, self.encoders)
                if not avail:
                    allc = formats.VIDEO_CONTAINERS.get(cont, {}).get("video_codecs", [])
                    avail = [c for c in allc if c in self.encoders] or allc
                gpu_flag = self.use_gpu_var.get() if hasattr(self, "use_gpu_var") else True
                if not gpu_flag:
                    avail = [c for c in avail if not formats.is_gpu_codec(c)]
                else:
                    gpu_c = [c for c in avail if formats.is_gpu_codec(c)]
                    cpu_c = [c for c in avail if c not in gpu_c]
                    avail = gpu_c + cpu_c
                display_vals = [formats.CODEC_DISPLAY.get(c, c) for c in avail]
                self.basic_video_codec_combo["values"] = display_vals
                if display_vals and self.basic_video_codec_var.get() not in display_vals:
                    self.basic_video_codec_var.set(display_vals[0])
                self._basic_video_codec_keys = avail
            else:
                self._basic_video_codec_keys = []
        # audio codec
        if hasattr(self, "basic_audio_codec_combo"):
            if mtype in (None, "audio", "video"):
                # determine format
                if mtype == "audio":
                    fmt_raw = self.format_var.get()
                    fmt_key = None
                    for k in formats.AUDIO_FORMAT_KEYS:
                        if formats.AUDIO_FORMATS[k]["name"] == fmt_raw:
                            fmt_key = k
                    if not fmt_key:
                        fmt_key = self.cfg.get("audio_format") or self.cfg.get("last_format", {}).get("audio", "mp3")
                    avail = formats.audio_format_codecs(fmt_key, self.encoders)
                    if not avail:
                        avail = formats.AUDIO_FORMATS.get(fmt_key, {}).get("codecs", [])
                else:
                    # video: audio codecs from container
                    cont_raw = self.format_var.get()
                    cont = self._container_key_from_display(cont_raw)
                    if cont not in formats.VIDEO_CONTAINERS:
                        cont = self.cfg.get("video_container") or self.cfg.get("last_format", {}).get("video", "mp4")
                    avail = formats.container_audio_codecs(cont, self.encoders)
                    if not avail:
                        avail = formats.VIDEO_CONTAINERS.get(cont, {}).get("audio_codecs", [])
                display_vals = [formats.CODEC_DISPLAY.get(c, c) for c in avail]
                self.basic_audio_codec_combo["values"] = display_vals
                if display_vals and self.basic_audio_codec_var.get() not in display_vals:
                    self.basic_audio_codec_var.set(display_vals[0])
                self._basic_audio_codec_keys = avail
            else:
                self._basic_audio_codec_keys = []

    def _on_format_change(self, _evt=None):
        sel = self.tree.selection()
        if not sel:
            return
        jid = sel[0]
        job = None
        for j in self.converter.get_jobs():
            if j.id == jid:
                job = j
                break
        if job is None:
            return
        mt = job.media_type
        name = self.format_var.get()
        if mt == "image":
            for f in formats.IMAGE_FORMATS:
                if f["name"] == name:
                    self.cfg["image_format"] = f["key"]
                    self.cfg.setdefault("last_format", {})["image"] = f["key"]
        elif mt == "video":
            for k in formats.VIDEO_CONTAINER_KEYS:
                if formats.VIDEO_CONTAINERS[k]["name"] == name:
                    self.cfg["video_container"] = k
                    self.cfg.setdefault("last_format", {})["video"] = k
        elif mt == "audio":
            for k in formats.AUDIO_FORMAT_KEYS:
                if formats.AUDIO_FORMATS[k]["name"] == name:
                    self.cfg["audio_format"] = k
                    self.cfg.setdefault("last_format", {})["audio"] = k
        # keep the advanced selectors in sync with the basic one
        if mt == "image" and hasattr(self, "adv_image_format_var"):
            self.adv_image_format_var.set(name)
        elif mt == "audio" and hasattr(self, "adv_audio_format_var"):
            self.adv_audio_format_var.set(name)
        elif mt == "video" and "container_override" in self._adv_vars:
            self._adv_vars["container_override"][0].set(name)
        config.save(self.cfg)
        try:
            self._refresh_basic_codecs()
        except Exception:
            pass
        try:
            self._refresh_advanced_codecs()
        except Exception:
            pass
        try:
            self._toggle_progressive_state()
        except Exception:
            pass

    def _choose_outdir(self):
        d = filedialog.askdirectory(title=t("output_dir", self.lang))
        if d:
            self.outdir_var.set(d)

    # ---------- settings load/save ----------
    def _load_settings_to_ui(self):
        cfg = self.cfg
        self.outdir_var.set(cfg.get("output_dir", ""))
        self.overwrite_var.set(cfg.get("overwrite", False))
        self.suffix_var.set(cfg.get("suffix", "_converted"))
        self.threads_var.set(str(cfg.get("threads", 2)))
        self.keepstruct_var.set(cfg.get("keep_structure", False))
        self.quality_var.set(cfg.get("last_quality", "Recomendado"))
        if "basic_scale" in cfg:
            self.basic_scale_var.set(cfg.get("basic_scale", "original"))
        if "basic_fps" in cfg:
            self.basic_fps_var.set(cfg.get("basic_fps", "original"))
        if "image_quality_basic" in cfg:
            self.img_quality_var.set(str(cfg.get("image_quality_basic")))
        if "image_resize_basic" in cfg:
            self.img_resize_var.set(str(cfg.get("image_resize_basic")))
        if "remove_metadata_basic" in cfg:
            self.remove_meta_var.set(bool(cfg.get("remove_metadata_basic")))
        if "optimize_basic" in cfg:
            self.optimize_var.set(bool(cfg.get("optimize_basic")))
        if "progressive_basic" in cfg:
            self.progressive_var.set(bool(cfg.get("progressive_basic")))
        self.use_gpu_var.set(cfg.get("use_gpu", True))
        if hasattr(self, "sound_var"):
            self.sound_var.set(cfg.get("sound_on_finish", True))
        self.mode_var.set("advanced" if cfg.get("advanced_mode") else "basic")
        # advanced vars
        adv = cfg.get("advanced", {}) or {}
        for key, (var, widget, kind) in self._adv_vars.items():
            if key in adv and adv[key] is not None:
                v = adv[key]
                if key in ("video_codec", "audio_codec"):
                    v = formats.CODEC_DISPLAY.get(str(v), str(v))
                var.set(str(v) if kind != "check" else bool(v))
        # advanced image format
        if hasattr(self, "adv_image_format_var"):
            cur_key = cfg.get("image_format") or cfg.get("last_format", {}).get("image", "jpg")
            for f in formats.IMAGE_FORMATS:
                if f["key"] == cur_key:
                    self.adv_image_format_var.set(f["name"])
        # advanced audio format
        if hasattr(self, "adv_audio_format_var"):
            cur_key = cfg.get("audio_format") or cfg.get("last_format", {}).get("audio", "mp3")
            for k in formats.AUDIO_FORMAT_KEYS:
                if k == cur_key:
                    self.adv_audio_format_var.set(formats.AUDIO_FORMATS[k]["name"])
        # toggle mode ui
        if cfg.get("advanced_mode"):
            self.basic_frame.pack_forget()
            self.advanced_frame.pack(fill="both", expand=True)
        # advanced codecs refresh
        try:
            self._refresh_advanced_codecs()
        except Exception:
            pass
        try:
            self._toggle_bitrate_mode()
        except Exception:
            pass
        try:
            self._toggle_custom_rows()
        except Exception:
            pass
        try:
            self._update_layout_for_type(self._selected_media_type())
        except Exception:
            pass

    def _collect_settings(self):
        cfg = self.cfg
        # sync advanced image format selection
        if hasattr(self, "adv_image_format_var"):
            name = self.adv_image_format_var.get()
            for f in formats.IMAGE_FORMATS:
                if f["name"] == name:
                    cfg["image_format"] = f["key"]
                    cfg.setdefault("last_format", {})["image"] = f["key"]
        # sync advanced audio format selection
        if hasattr(self, "adv_audio_format_var"):
            name = self.adv_audio_format_var.get()
            for k in formats.AUDIO_FORMAT_KEYS:
                if formats.AUDIO_FORMATS[k]["name"] == name:
                    cfg["audio_format"] = k
                    cfg.setdefault("last_format", {})["audio"] = k
        cfg["output_dir"] = self.outdir_var.get().strip()
        cfg["overwrite"] = bool(self.overwrite_var.get())
        cfg["suffix"] = self.suffix_var.get().strip() or "_converted"
        try:
            cfg["threads"] = max(1, min(8, int(self.threads_var.get())))
        except ValueError:
            cfg["threads"] = 2
        cfg["keep_structure"] = bool(self.keepstruct_var.get())
        cfg["last_quality"] = self.quality_var.get()
        cfg["basic_scale"] = self.basic_scale_var.get()
        cfg["basic_fps"] = self.basic_fps_var.get()
        cfg["use_gpu"] = bool(self.use_gpu_var.get())
        if hasattr(self, "sound_var"):
            cfg["sound_on_finish"] = bool(self.sound_var.get())
        cfg["advanced_mode"] = (self.mode_var.get() == "advanced")

        # image settings from basic
        try:
            cfg["image_quality_basic"] = int(self.img_quality_var.get())
        except ValueError:
            cfg["image_quality_basic"] = 85
        try:
            cfg["image_resize_basic"] = float(self.img_resize_var.get())
        except ValueError:
            cfg["image_resize_basic"] = 1.0

        # basic image settings
        try:
            cfg["image_quality_basic"] = int(self.img_quality_var.get())
        except ValueError:
            cfg["image_quality_basic"] = 85
        try:
            cfg["image_resize_basic"] = float(self.img_resize_var.get())
        except ValueError:
            cfg["image_resize_basic"] = 1.0
        cfg["remove_metadata_basic"] = bool(self.remove_meta_var.get())
        cfg["optimize_basic"] = bool(self.optimize_var.get())
        cfg["progressive_basic"] = bool(self.progressive_var.get())

        # advanced
        adv = {}
        for key, (var, widget, kind) in self._adv_vars.items():
            v = var.get()
            if kind == "check":
                adv[key] = bool(v)
            elif kind == "spin":
                try:
                    adv[key] = int(v)
                except ValueError:
                    try:
                        adv[key] = float(v)
                    except ValueError:
                        adv[key] = v
            else:
                adv[key] = v
        cfg["advanced"] = dict(adv)

        # map advanced codec display -> key (for the conversion settings)
        if "video_codec" in adv:
            keys = getattr(self, "_video_codec_keys", [])
            adv["video_codec"] = self._codec_key_from_display(adv["video_codec"], keys)
        if "audio_codec" in adv:
            keys = getattr(self, "_audio_codec_keys", [])
            adv["audio_codec"] = self._codec_key_from_display(adv["audio_codec"], keys)
        if "container_override" in adv:
            adv["video_container_override"] = self._container_key_from_display(adv["container_override"])

        # build settings dict for converter
        basic_vc = None
        basic_ac = None
        if not cfg["advanced_mode"]:
            if hasattr(self, "_basic_video_codec_keys"):
                basic_vc = self._codec_key_from_display(self.basic_video_codec_var.get(), self._basic_video_codec_keys)
            if hasattr(self, "_basic_audio_codec_keys"):
                basic_ac = self._codec_key_from_display(self.basic_audio_codec_var.get(), self._basic_audio_codec_keys)

        settings = {
            "output_dir": cfg["output_dir"],
            "overwrite": cfg["overwrite"],
            "suffix": cfg["suffix"],
            "threads": cfg["threads"],
            "keep_structure": cfg["keep_structure"],
            "quality": cfg["last_quality"],
            "advanced_mode": cfg["advanced_mode"],
            "image_format": cfg.get("image_format"),
            "video_container": cfg.get("video_container"),
            "audio_format": cfg.get("audio_format"),
            "video_codec": basic_vc,
            "audio_codec": basic_ac,
            "scale": cfg.get("basic_scale", "original"),
            "fps": cfg.get("basic_fps", "original"),
            "use_gpu": cfg.get("use_gpu", True),
            "image_quality": cfg.get("image_quality_basic", 85),
            "image_resize": cfg.get("image_resize_basic", 1.0),
            "remove_metadata": bool(self.remove_meta_var.get()),
            "optimize": bool(self.optimize_var.get()),
            "progressive": bool(self.progressive_var.get()),
            "advanced": adv,
            "lang": self.lang,
            "_ffmpeg": self.ffmpeg_path,
            "_ffprobe": self.ffprobe_path,
        }
        # advanced overrides for image
        if cfg["advanced_mode"]:
            adv = cfg["advanced"]
            settings["image_quality"] = adv.get("image_quality", settings["image_quality"])
            try:
                settings["image_quality"] = int(settings["image_quality"])
            except (TypeError, ValueError):
                pass
            try:
                settings["image_resize"] = float(adv.get("image_resize", settings["image_resize"]))
            except (TypeError, ValueError):
                pass
            settings["remove_metadata"] = bool(adv.get("remove_metadata", settings["remove_metadata"]))
            settings["optimize"] = bool(adv.get("optimize", settings["optimize"]))
            settings["progressive"] = bool(adv.get("progressive", settings["progressive"]))
        return cfg, settings

    def _save_settings(self):
        cfg, _ = self._collect_settings()
        config.save(cfg)
        self.status_label.configure(text=t("settings_saved", self.lang))

    # ---------- conversion ----------
    def _start_conversion(self):
        if self.converter.is_running():
            return
        if not self.converter.get_jobs():
            messagebox.showinfo(t("info", self.lang), t("no_files", self.lang))
            return
        cfg, settings = self._collect_settings()
        config.save(cfg)

        if not self.ffmpeg_path and any(j.media_type in ("video", "audio") for j in self.converter.get_jobs()):
            if not messagebox.askyesno(t("warn", self.lang), t("no_ffmpeg", self.lang)):
                return

        # upscale warning: converting to higher res/fps than original
        upscale = False
        if settings.get("advanced_mode"):
            adv = settings.get("advanced", {}) or {}
            scale_sel = adv.get("scale", "original")
            fps_sel = adv.get("fps", "original")
        else:
            scale_sel = settings.get("scale", "original")
            fps_sel = settings.get("fps", "original")
        for j in self.converter.get_jobs():
            if j.media_type != "video":
                continue
            info = j.info
            if info is None:
                info = ffmpeg.probe(self.ffprobe_path, j.input_path)
                j.info = info
            if not info:
                continue
            v = info.get("video") or {}
            orig_w = v.get("width") or 0
            orig_h = v.get("height") or 0
            # original fps
            orig_fps = 0
            rfr = v.get("r_frame_rate", "")
            try:
                if "/" in rfr:
                    a, b = rfr.split("/")
                    orig_fps = float(a) / float(b) if float(b) else 0
                else:
                    orig_fps = float(rfr)
            except (ValueError, TypeError, ZeroDivisionError):
                orig_fps = 0
            # target height
            target_h = None
            target_w = None
            if scale_sel == "custom":
                if settings.get("advanced_mode"):
                    adv = settings.get("advanced", {}) or {}
                    target_w = _safe_int(adv.get("custom_width"))
                    target_h = _safe_int(adv.get("custom_height"))
            elif scale_sel not in ("original", ""):
                try:
                    target_h = int(scale_sel)
                except ValueError:
                    target_h = None
            target_fps = None
            if fps_sel == "custom":
                if settings.get("advanced_mode"):
                    adv = settings.get("advanced", {}) or {}
                    target_fps = _safe_int(adv.get("custom_fps"))
            elif fps_sel not in ("original", ""):
                try:
                    target_fps = int(fps_sel)
                except ValueError:
                    target_fps = None
            if target_h is not None and orig_h and target_h > orig_h * 1.05:
                upscale = True
            if target_w is not None and orig_w and target_w > orig_w * 1.05:
                upscale = True
            if target_fps is not None and orig_fps and target_fps > orig_fps * 1.05:
                upscale = True
        if upscale:
            if not messagebox.askyesno(t("warn", self.lang), t("upscale_warning", self.lang)):
                return

        self.add_btn.configure(state="disabled")
        self.remove_btn.configure(state="disabled")
        self.clear_btn.configure(state="disabled")

        self._busy = True
        self.convert_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self.progress["value"] = 0
        self.status_label.configure(text=t("status_converting", self.lang))
        self._log("=== " + t("status_converting", self.lang) + " ===")

        self.converter.start(settings, self.encoders)

    def _cancel_conversion(self):
        self.converter.cancel()
        self.cancel_btn.configure(state="disabled")
        self.status_label.configure(text=t("status_cancelling", self.lang))

    # ---------- callbacks from converter (worker threads) ----------
    def _cb_progress(self, job_id, pct, msg):
        self._event_queue.put(("progress", job_id, pct, msg))

    def _cb_item_done(self, job_id, success, error):
        self._event_queue.put(("item_done", job_id, success, error))

    def _cb_finished(self):
        self._event_queue.put(("finished",))

    def _cb_log(self, msg):
        self._event_queue.put(("log", msg))

    def _poll_events(self):
        try:
            while True:
                ev = self._event_queue.get_nowait()
                self._handle_event(ev)
        except queue.Empty:
            pass
        self.after(100, self._poll_events)

    def _handle_event(self, ev):
        kind = ev[0]
        if kind == "progress":
            _, job_id, pct, msg = ev
            try:
                self.tree.set(job_id, "progress", f"{pct}%" if pct and pct >= 0 else "...")
                self.tree.set(job_id, "status", self._status_label("converting"))
            except Exception:
                pass
            if pct and pct >= 0:
                # global progress: average of jobs
                jobs = self.converter.get_jobs()
                if jobs:
                    avg = sum(j.progress for j in jobs) / len(jobs)
                    self.progress["value"] = avg
        elif kind == "item_done":
            _, job_id, success, error = ev
            job = None
            for j in self.converter.get_jobs():
                if j.id == job_id:
                    job = j
                    break
            status = "done" if success else ("cancelled" if error == "cancelled" else "error")
            try:
                self.tree.set(job_id, "status", self._status_label(status))
                self.tree.set(job_id, "progress", "100%" if success else "")
            except Exception:
                pass
            if success:
                self._log(f"OK: {os.path.basename(job.input_path) if job else job_id} -> {job.output_path if job else ''}")
            else:
                self._log(f"ERR: {os.path.basename(job.input_path) if job else job_id}: {error}")
        elif kind == "log":
            _, msg = ev
            self._log(msg)
        elif kind == "finished":
            self._busy = False
            self.convert_btn.configure(state="normal")
            self.cancel_btn.configure(state="disabled")
            self.add_btn.configure(state="normal")
            self.remove_btn.configure(state="normal")
            self.clear_btn.configure(state="normal")
            jobs = self.converter.get_jobs()
            errors = sum(1 for j in jobs if j.status == "error")
            cancelled = sum(1 for j in jobs if j.status == "cancelled")
            if errors:
                msg = t("done_with_errors", self.lang)
            elif cancelled:
                msg = t("status_cancelled", self.lang)
            else:
                msg = t("status_done", self.lang)
            self.status_label.configure(text=msg)
            self._log("=== " + msg + " ===")
            done = sum(1 for j in jobs if j.status == "done")
            if jobs and done == len(jobs):
                self.progress["value"] = 100
            if not cancelled and self.cfg.get("sound_on_finish", True):
                try:
                    from . import utils
                    utils.play_done_sound()
                except Exception:
                    pass

    def _log(self, msg):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _toggle_log(self):
        if self._log_visible:
            self.log_frame.pack_forget()
            self._log_visible = False
            self.log_btn.configure(text=t("show_log", self.lang))
        else:
            self.log_frame.pack(fill="both", expand=True, pady=(6, 0))
            self._log_visible = True
            self.log_btn.configure(text=t("hide_log", self.lang))

    def _change_language(self):
        code = self._language_dialog(
            t("lang_pick_title", self.lang),
            t("lang_pick_msg", self.lang),
            self.lang,
        )
        if code and code != self.lang:
            self.lang = code
            self.cfg["app_language"] = code
            config.save(self.cfg)
            messagebox.showinfo(t("info", code), t("restart_language", code))

    def _post_init(self):
        if not self.ffmpeg_path:
            self.status_label.configure(text=t("status_ffmpeg_missing", self.lang))
            self._log(t("no_ffmpeg", self.lang))
        else:
            self._log("FFmpeg: " + ffmpeg.version(self.ffmpeg_path))
            if self.gpu_encoders:
                self._log("GPU: " + ", ".join(sorted(self.gpu_encoders)))
            else:
                self._log("GPU: none detected (CPU encoders only)")

    def _on_close(self):
        if self.converter.is_running():
            if not messagebox.askyesno(t("warn", self.lang), t("confirm_exit_running", self.lang)):
                return
            self.converter.cancel()
            try:
                self.converter.wait(5)
            except Exception:
                pass
        self.destroy()

    def _open_output(self):
        path = self.outdir_var.get().strip()
        if not path:
            sel = self.tree.selection()
            if sel:
                jid = sel[0]
                job = None
                for j in self.converter.get_jobs():
                    if j.id == jid:
                        job = j
                        break
                if job:
                    path = os.path.dirname(job.input_path)
        if not path:
            path = os.getcwd()
        try:
            os.makedirs(path, exist_ok=True)
        except Exception:
            pass
        try:
            if os.name == "nt":
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception:
            messagebox.showinfo(t("info", self.lang), t("open_folder_error", self.lang))

    def _on_tree_double_click(self, _evt=None):
        sel = self.tree.selection()
        if not sel:
            return
        jid = sel[0]
        job = None
        for j in self.converter.get_jobs():
            if j.id == jid:
                job = j
                break
        if job and job.status == "done" and job.output_path and os.path.exists(job.output_path):
            path = os.path.dirname(job.output_path)
        elif job:
            path = os.path.dirname(job.input_path)
        else:
            path = self.outdir_var.get().strip() or os.getcwd()
        try:
            os.makedirs(path, exist_ok=True)
            if os.name == "nt":
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception:
            pass

    # advanced codec refresh on container change not wired; ok for v1


def main():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
