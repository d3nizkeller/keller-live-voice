"""Графический интерфейс (tkinter, тёмная тема).

Все функции открыты сразу: ни ключей, ни подписок, ни счётчиков дней.
tkinter входит в стандартный Python для Windows, поэтому .exe собирается
без дополнительных GUI-зависимостей.
"""

from __future__ import annotations

import queue
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import font as tkfont
from tkinter import messagebox, ttk

from .hub import Hub
from .model import KIND_TITLES, ALL_KINDS
from .overlay import OverlayServer, WIDGETS
from .settings import APP_TITLE, APP_VERSION
from .voices import display, get_voices, russian_first

BG = "#0e1017"
PANEL = "#161a24"
LINE = "#232937"
FG = "#e8ecf4"
MUTED = "#8b94a8"
ACCENT = "#46e0c0"
WARN = "#ffb347"
BAD = "#ff5c6e"

PLATFORMS = {"TikTok LIVE": "tiktok", "Twitch": "twitch", "Демо-эфир (проверка)": "demo"}


class App(tk.Tk):
    def __init__(self, settings) -> None:
        super().__init__()
        self.settings = settings
        self.title(f"{APP_TITLE} {APP_VERSION} — бесплатно, без подписок")
        self.geometry("1040x720")
        self.minsize(900, 620)
        self.configure(bg=BG)

        self._ui_queue: "queue.Queue[tuple]" = queue.Queue()
        self.voices = []
        self.hub = Hub(settings, log=self._log_async)
        self.hub.subscribe(self._event_async)
        self.hub.on_status(self._status_async)
        self.overlay = OverlayServer(self.hub, log=self._log_async)

        self._init_style()
        self._build()
        self._load_voices_async()

        if settings.get("overlay_enabled", True):
            self.overlay.start()
            self._refresh_urls()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(120, self._drain)
        self.after(1000, self._tick)

    # ---------- стиль ----------
    def _init_style(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        default = tkfont.nametofont("TkDefaultFont")
        default.configure(family="Segoe UI", size=10)
        style.configure(".", background=BG, foreground=FG, fieldbackground=PANEL, bordercolor=LINE)
        style.configure("TFrame", background=BG)
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("TLabel", background=BG, foreground=FG)
        style.configure("Muted.TLabel", background=BG, foreground=MUTED)
        style.configure("Panel.TLabel", background=PANEL, foreground=FG)
        style.configure("Head.TLabel", background=BG, foreground=FG, font=("Segoe UI", 15, "bold"))
        style.configure("Stat.TLabel", background=PANEL, foreground=ACCENT, font=("Segoe UI", 16, "bold"))
        style.configure("TCheckbutton", background=BG, foreground=FG)
        style.map("TCheckbutton", background=[("active", BG)])
        style.configure("TButton", background=PANEL, foreground=FG, borderwidth=0, padding=(12, 8))
        style.map("TButton", background=[("active", LINE)])
        style.configure("Accent.TButton", background=ACCENT, foreground="#08110f", font=("Segoe UI", 10, "bold"))
        style.map("Accent.TButton", background=[("active", "#37c2a6")])
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background=PANEL, foreground=MUTED, padding=(16, 9))
        style.map("TNotebook.Tab", background=[("selected", BG)], foreground=[("selected", ACCENT)])
        style.configure("TCombobox", fieldbackground=PANEL, background=PANEL, foreground=FG, arrowcolor=FG)
        style.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", FG)])
        style.configure("TEntry", fieldbackground=PANEL, foreground=FG, insertcolor=FG)
        style.configure("Horizontal.TScale", background=BG, troughcolor=PANEL)
        style.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, borderwidth=0)
        style.configure("Treeview.Heading", background=LINE, foreground=FG)

    # ---------- каркас ----------
    def _build(self) -> None:
        top = ttk.Frame(self, padding=(16, 12))
        top.pack(fill="x")
        ttk.Label(top, text=APP_TITLE, style="Head.TLabel").pack(side="left")
        ttk.Label(top, text="  ·  всё бесплатно, навсегда", style="Muted.TLabel").pack(side="left")
        self.status_lbl = ttk.Label(top, text="● не подключено", style="Muted.TLabel")
        self.status_lbl.pack(side="right")

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        self.tab_live = ttk.Frame(self.nb, padding=14)
        self.tab_voice = ttk.Frame(self.nb, padding=14)
        self.tab_filter = ttk.Frame(self.nb, padding=14)
        self.tab_obs = ttk.Frame(self.nb, padding=14)
        self.tab_log = ttk.Frame(self.nb, padding=14)
        self.tab_about = ttk.Frame(self.nb, padding=14)
        for frame, name in (
            (self.tab_live, "Эфир"), (self.tab_voice, "Озвучка"), (self.tab_filter, "Фильтры"),
            (self.tab_obs, "OBS и виджеты"), (self.tab_log, "Журнал"), (self.tab_about, "О программе"),
        ):
            self.nb.add(frame, text=name)

        self._build_live()
        self._build_voice()
        self._build_filters()
        self._build_obs()
        self._build_log()
        self._build_about()

        self.bottom = ttk.Label(self, text="Готово к работе", style="Muted.TLabel", padding=(16, 6))
        self.bottom.pack(fill="x")

    # ---------- вкладка «Эфир» ----------
    def _build_live(self) -> None:
        f = self.tab_live
        row = ttk.Frame(f)
        row.pack(fill="x")
        ttk.Label(row, text="Платформа").pack(side="left")
        current = next((k for k, v in PLATFORMS.items() if v == self.settings.get("platform")), "TikTok LIVE")
        self.platform_cb = ttk.Combobox(row, values=list(PLATFORMS), state="readonly", width=24)
        self.platform_cb.set(current)
        self.platform_cb.pack(side="left", padx=8)
        ttk.Label(row, text="Ник стримера").pack(side="left")
        self.channel_var = tk.StringVar(value=self.settings.get("channel", ""))
        entry = ttk.Entry(row, textvariable=self.channel_var, width=28)
        entry.pack(side="left", padx=8)
        entry.bind("<Return>", lambda _e: self._connect())
        ttk.Button(row, text="Подключить", style="Accent.TButton", command=self._connect).pack(side="left", padx=4)
        ttk.Button(row, text="Отключить", command=self._disconnect).pack(side="left")

        ttk.Label(f, text="Стример должен быть в эфире. Для проверки без эфира выберите «Демо-эфир».",
                  style="Muted.TLabel").pack(anchor="w", pady=(8, 12))

        stats = ttk.Frame(f, style="Panel.TFrame", padding=12)
        stats.pack(fill="x")
        self.stat_vars = {}
        items = [("messages", "Сообщения"), ("likes", "Лайки"), ("gifts", "Подарки"),
                 ("diamonds", "Алмазы"), ("follows", "Подписки"), ("uptime", "Эфир")]
        for i, (key, title) in enumerate(items):
            cell = ttk.Frame(stats, style="Panel.TFrame")
            cell.grid(row=0, column=i, padx=14, sticky="w")
            var = tk.StringVar(value="0")
            ttk.Label(cell, textvariable=var, style="Stat.TLabel").pack(anchor="w")
            ttk.Label(cell, text=title, style="Panel.TLabel").pack(anchor="w")
            self.stat_vars[key] = var

        ttk.Label(f, text="Лента событий", style="Head.TLabel").pack(anchor="w", pady=(16, 6))
        wrap = ttk.Frame(f)
        wrap.pack(fill="both", expand=True)
        self.feed = tk.Listbox(wrap, bg=PANEL, fg=FG, bd=0, highlightthickness=0,
                               activestyle="none", selectbackground=LINE, font=("Segoe UI", 10))
        scroll = ttk.Scrollbar(wrap, orient="vertical", command=self.feed.yview)
        self.feed.configure(yscrollcommand=scroll.set)
        self.feed.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    # ---------- вкладка «Озвучка» ----------
    def _build_voice(self) -> None:
        f = self.tab_voice
        self.tts_enabled = self._check(f, "tts_enabled", "Озвучивать чат", row=0)
        ttk.Label(f, text="Голос TikTok / демо").grid(row=1, column=0, sticky="w", pady=6)
        self.voice_cb = ttk.Combobox(f, width=52, state="readonly")
        self.voice_cb.grid(row=1, column=1, sticky="w", padx=8)
        self.voice_cb.bind("<<ComboboxSelected>>", self._voice_changed)
        ttk.Button(f, text="Проверить голос", command=self._test_voice).grid(row=1, column=2, padx=6)

        ttk.Label(f, text="Голос Twitch").grid(row=2, column=0, sticky="w", pady=6)
        self.voice_twitch_cb = ttk.Combobox(f, width=52, state="readonly")
        self.voice_twitch_cb.grid(row=2, column=1, sticky="w", padx=8)
        self.voice_twitch_cb.bind("<<ComboboxSelected>>", lambda _e: self._set("voice_twitch", self._voice_id(self.voice_twitch_cb)))

        self._slider(f, "rate", "Скорость", -50, 50, 3)
        self._slider(f, "volume", "Громкость", -50, 50, 4)
        self._slider(f, "pitch", "Тон", -50, 50, 5)
        self._check(f, "read_nickname", "Читать ник зрителя перед сообщением", row=6)

        ttk.Label(f, text="Что озвучивать", style="Head.TLabel").grid(row=7, column=0, columnspan=3, sticky="w", pady=(16, 6))
        kinds = ttk.Frame(f)
        kinds.grid(row=8, column=0, columnspan=3, sticky="w")
        for i, kind in enumerate(ALL_KINDS):
            var = tk.BooleanVar(value=bool(self.settings.get(f"speak_{kind}", kind == "chat")))
            cb = ttk.Checkbutton(kinds, text=KIND_TITLES[kind], variable=var,
                                 command=lambda k=kind, v=var: self._set(f"speak_{k}", v.get()))
            cb.grid(row=i // 4, column=i % 4, sticky="w", padx=(0, 18), pady=3)

        ttk.Label(f, text="Личный голос зрителя", style="Head.TLabel").grid(row=9, column=0, columnspan=3, sticky="w", pady=(16, 6))
        personal = ttk.Frame(f)
        personal.grid(row=10, column=0, columnspan=3, sticky="we")
        self.pv_nick = ttk.Entry(personal, width=22)
        self.pv_nick.pack(side="left")
        self.pv_nick.insert(0, "ник зрителя")
        self.pv_voice = ttk.Combobox(personal, width=44, state="readonly")
        self.pv_voice.pack(side="left", padx=8)
        ttk.Button(personal, text="Назначить", command=self._assign_voice).pack(side="left")
        ttk.Button(personal, text="Удалить выбранное", command=self._remove_voice).pack(side="left", padx=6)
        self.pv_list = tk.Listbox(f, height=5, bg=PANEL, fg=FG, bd=0, highlightthickness=0, activestyle="none")
        self.pv_list.grid(row=11, column=0, columnspan=3, sticky="we", pady=8)
        self._refresh_personal()

    def _slider(self, parent, key, title, lo, hi, row) -> None:
        ttk.Label(parent, text=title).grid(row=row, column=0, sticky="w", pady=4)
        var = tk.IntVar(value=int(self.settings.get(key, 0)))
        lbl = ttk.Label(parent, textvariable=var, style="Muted.TLabel", width=5)
        scale = ttk.Scale(parent, from_=lo, to=hi, orient="horizontal", length=320,
                          command=lambda v, k=key, sv=var: self._slide(k, sv, v))
        scale.set(var.get())
        scale.grid(row=row, column=1, sticky="w", padx=8)
        lbl.grid(row=row, column=2, sticky="w")

    def _slide(self, key, var, value) -> None:
        iv = int(float(value))
        var.set(iv)
        self._set(key, iv)

    def _check(self, parent, key, text, row=None, column=0, span=1):
        var = tk.BooleanVar(value=bool(self.settings.get(key)))
        cb = ttk.Checkbutton(parent, text=text, variable=var, command=lambda: self._set(key, var.get()))
        if row is None:
            cb.pack(anchor="w", pady=3)
        else:
            cb.grid(row=row, column=column, columnspan=span, sticky="w", pady=3)
        return var

    # ---------- вкладка «Фильтры» ----------
    def _build_filters(self) -> None:
        f = self.tab_filter
        left = ttk.Frame(f)
        left.pack(side="left", fill="both", expand=True)
        right = ttk.Frame(f)
        right.pack(side="left", fill="both", expand=True, padx=(24, 0))

        ttk.Label(left, text="Что вырезать из текста", style="Head.TLabel").pack(anchor="w", pady=(0, 6))
        for key, text in (
            ("skip_commands", "Не озвучивать команды (!команда, /команда)"),
            ("strip_urls", "Убирать ссылки"),
            ("strip_mentions", "Вырезать @упоминания"),
            ("strip_emoji", "Убирать эмодзи"),
            ("squeeze_repeats", "Сжимать «привеееет» → «привет»"),
            ("mask_profanity", "Заменять мат словом «цензура»"),
            ("skip_profanity", "Вообще не озвучивать сообщения с матом"),
            ("skip_duplicates", "Гасить повторы"),
            ("only_cyrillic", "Только сообщения с русскими буквами"),
        ):
            self._check(left, key, text)

        ttk.Label(right, text="Пороги", style="Head.TLabel").pack(anchor="w", pady=(0, 6))
        self.filter_vars = {}
        for key, title in (("min_chars", "Минимум букв в сообщении"), ("max_chars", "Максимум символов"),
                           ("dupe_window", "Окно повторов, сек"), ("min_likes", "Минимум лайков для озвучки"),
                           ("min_diamonds", "Минимум алмазов подарка")):
            row = ttk.Frame(right)
            row.pack(fill="x", pady=3)
            ttk.Label(row, text=title, width=32).pack(side="left")
            var = tk.StringVar(value=str(self.settings.get(key)))
            ent = ttk.Entry(row, textvariable=var, width=8)
            ent.pack(side="left")
            ent.bind("<FocusOut>", lambda _e, k=key, v=var: self._set_int(k, v))
            ent.bind("<Return>", lambda _e, k=key, v=var: self._set_int(k, v))
            self.filter_vars[key] = var

        ttk.Label(right, text="Свои запрещённые слова (через запятую)", style="Muted.TLabel").pack(anchor="w", pady=(12, 2))
        self.bad_words = tk.Text(right, height=3, bg=PANEL, fg=FG, bd=0, insertbackground=FG, wrap="word")
        self.bad_words.pack(fill="x")
        self.bad_words.insert("1.0", self.settings.get("extra_bad_words", ""))
        self.bad_words.bind("<FocusOut>", lambda _e: self._set("extra_bad_words", self.bad_words.get("1.0", "end").strip()))

        ttk.Label(right, text="Не озвучивать этих зрителей (ники через запятую)", style="Muted.TLabel").pack(anchor="w", pady=(12, 2))
        self.blocked = tk.Text(right, height=3, bg=PANEL, fg=FG, bd=0, insertbackground=FG, wrap="word")
        self.blocked.pack(fill="x")
        self.blocked.insert("1.0", self.settings.get("blocked_users", ""))
        self.blocked.bind("<FocusOut>", lambda _e: self._set("blocked_users", self.blocked.get("1.0", "end").strip()))

    # ---------- вкладка «OBS» ----------
    def _build_obs(self) -> None:
        f = self.tab_obs
        row = ttk.Frame(f)
        row.pack(fill="x")
        ttk.Label(row, text="Порт").pack(side="left")
        self.port_var = tk.StringVar(value=str(self.settings.get("overlay_port", 8765)))
        ttk.Entry(row, textvariable=self.port_var, width=8).pack(side="left", padx=8)
        ttk.Button(row, text="Запустить сервер", style="Accent.TButton", command=self._start_overlay).pack(side="left", padx=4)
        ttk.Button(row, text="Остановить", command=self._stop_overlay).pack(side="left")
        ttk.Button(row, text="Открыть список виджетов", command=self._open_index).pack(side="left", padx=8)
        self.lan_var = self._check(f, "overlay_lan", "Разрешить доступ с других устройств в сети")
        ttk.Label(f, text="В OBS: Источники → + → Браузер → вставьте ссылку. Фон прозрачный.",
                  style="Muted.TLabel").pack(anchor="w", pady=(6, 12))
        self.url_frame = ttk.Frame(f)
        self.url_frame.pack(fill="both", expand=True)
        self._refresh_urls()

    def _refresh_urls(self) -> None:
        for child in self.url_frame.winfo_children():
            child.destroy()
        base = self.overlay.base_url
        if not base:
            ttk.Label(self.url_frame, text="Сервер остановлен", style="Muted.TLabel").pack(anchor="w")
            return
        for slug, title in WIDGETS.items():
            url = f"{base}/{slug}"
            card = ttk.Frame(self.url_frame, style="Panel.TFrame", padding=(12, 8))
            card.pack(fill="x", pady=4)
            ttk.Label(card, text=title, style="Panel.TLabel", width=34).pack(side="left")
            ttk.Label(card, text=url, style="Panel.TLabel").pack(side="left", padx=8)
            ttk.Button(card, text="Копировать", command=lambda u=url: self._copy(u)).pack(side="right")

    def _copy(self, text: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(text)
        self.bottom.configure(text=f"Скопировано: {text}")

    def _start_overlay(self) -> None:
        try:
            port = int(self.port_var.get())
        except ValueError:
            port = 8765
        self.settings.update({"overlay_port": port, "overlay_lan": bool(self.lan_var.get())})
        self.overlay.stop()
        got = self.overlay.start(port, bool(self.lan_var.get()))
        self._refresh_urls()
        self.bottom.configure(text=f"Оверлей на порту {got}" if got else "Не удалось запустить сервер")

    def _stop_overlay(self) -> None:
        self.overlay.stop()
        self._refresh_urls()
        self.bottom.configure(text="Оверлей остановлен")

    def _open_index(self) -> None:
        if self.overlay.base_url:
            webbrowser.open(self.overlay.base_url + "/")

    # ---------- вкладка «Журнал» ----------
    def _build_log(self) -> None:
        f = self.tab_log
        bar = ttk.Frame(f)
        bar.pack(fill="x")
        ttk.Button(bar, text="Очистить", command=lambda: self.log_text.delete("1.0", "end")).pack(side="left")
        ttk.Label(bar, text="🔊 — озвучено, · — пропущено фильтром", style="Muted.TLabel").pack(side="left", padx=12)
        self.log_text = tk.Text(f, bg=PANEL, fg=FG, bd=0, highlightthickness=0, wrap="word",
                                insertbackground=FG, font=("Consolas", 10))
        self.log_text.pack(fill="both", expand=True, pady=(8, 0))
        self.log_text.tag_configure("speech", foreground=ACCENT)
        self.log_text.tag_configure("muted", foreground=MUTED)
        self.log_text.tag_configure("gift", foreground=WARN)
        self.log_text.tag_configure("error", foreground=BAD)

    # ---------- вкладка «О программе» ----------
    def _build_about(self) -> None:
        f = self.tab_about
        text = (
            f"{APP_TITLE} {APP_VERSION}\n\n"
            "Бесплатная программа для стримеров: читает чат TikTok и Twitch вслух\n"
            "нейроголосами Microsoft Edge и отдаёт виджеты в OBS.\n\n"
            "• Все функции открыты сразу. Ключи, подписки и пробные периоды не используются.\n"
            "• Регистрация не нужна, аккаунты TikTok и Twitch не запрашиваются.\n"
            "• Голоса синтезируются бесплатно через edge-tts, интернет нужен только для синтеза.\n"
            "• Данные не покидают компьютер, кроме запросов к чату и синтезу речи.\n\n"
            "Лицензия: GNU AGPL-3.0-or-later. Исходный код открыт, программу можно\n"
            "свободно копировать, изучать и улучшать. Закрыть её и продавать нельзя —\n"
            "это гарантия того, что она останется бесплатной навсегда.\n\n"
            "Сторонние открытые библиотеки: TikTokLive, edge-tts, TikTokLiveProto.\n"
        )
        lbl = tk.Text(f, bg=BG, fg=FG, bd=0, highlightthickness=0, wrap="word", height=18)
        lbl.insert("1.0", text)
        lbl.configure(state="disabled")
        lbl.pack(fill="both", expand=True)

    # ---------- действия ----------
    def _set(self, key, value) -> None:
        self.settings.set(key, value)
        self.hub.apply_settings()

    def _set_int(self, key, var) -> None:
        try:
            self._set(key, int(var.get()))
        except ValueError:
            var.set(str(self.settings.get(key)))

    def _voice_id(self, combo) -> str:
        raw = combo.get()
        return raw.split("·")[-1].strip() if "·" in raw else raw.strip()

    def _voice_changed(self, _event=None) -> None:
        self._set("voice", self._voice_id(self.voice_cb))

    def _test_voice(self) -> None:
        self.hub.test_voice(self._voice_id(self.voice_cb))
        self.bottom.configure(text="Проверяю голос…")

    def _assign_voice(self) -> None:
        nick = self.pv_nick.get().strip().lstrip("@")
        vid = self._voice_id(self.pv_voice)
        if not nick or nick == "ник зрителя" or not vid:
            return
        table = dict(self.settings.get("user_voices", {}))
        table[nick] = vid
        self._set("user_voices", table)
        self._refresh_personal()

    def _remove_voice(self) -> None:
        sel = self.pv_list.curselection()
        if not sel:
            return
        line = self.pv_list.get(sel[0])
        nick = line.split(" → ")[0]
        table = dict(self.settings.get("user_voices", {}))
        table.pop(nick, None)
        self._set("user_voices", table)
        self._refresh_personal()

    def _refresh_personal(self) -> None:
        self.pv_list.delete(0, "end")
        for nick, vid in sorted((self.settings.get("user_voices", {}) or {}).items()):
            self.pv_list.insert("end", f"{nick} → {vid}")

    def _connect(self) -> None:
        platform = PLATFORMS.get(self.platform_cb.get(), "tiktok")
        channel = self.channel_var.get().strip()
        if platform != "demo" and not channel:
            messagebox.showinfo("Нужен ник", "Введите ник стримера, который сейчас в эфире.")
            return
        self.hub.connect(platform, channel)

    def _disconnect(self) -> None:
        self.hub.disconnect()

    # ---------- поток -> интерфейс ----------
    def _log_async(self, message: str) -> None:
        self._ui_queue.put(("log", message))

    def _event_async(self, event, speech) -> None:
        self._ui_queue.put(("event", event, speech))

    def _status_async(self, state: str, text: str) -> None:
        self._ui_queue.put(("status", state, text))

    def _drain(self) -> None:
        try:
            for _ in range(80):
                item = self._ui_queue.get_nowait()
                if item[0] == "event":
                    self._show_event(item[1], item[2])
                elif item[0] == "status":
                    self._show_status(item[1], item[2])
                else:
                    self._append_log(item[1], "muted")
        except queue.Empty:
            pass
        self.after(120, self._drain)

    def _show_event(self, event, speech) -> None:
        mark = "🔊" if speech else " ·"
        stamp = time.strftime("%H:%M:%S", time.localtime(event.ts))
        line = f"{stamp} {mark} [{event.platform}] {event.label}"
        self.feed.insert("end", line)
        if self.feed.size() > 400:
            self.feed.delete(0, self.feed.size() - 400)
        self.feed.yview_moveto(1.0)
        self._append_log(line + (f"\n      ↳ {speech}" if speech else ""),
                         "gift" if event.kind == "gift" else ("speech" if speech else "muted"))

    def _append_log(self, line: str, tag: str) -> None:
        self.log_text.insert("end", line + "\n", tag)
        if int(self.log_text.index("end-1c").split(".")[0]) > 900:
            self.log_text.delete("1.0", "200.0")
        self.log_text.see("end")
        self.bottom.configure(text=line[:120])

    def _show_status(self, state: str, text: str) -> None:
        color = {"connected": ACCENT, "connecting": WARN, "error": BAD}.get(state, MUTED)
        self.status_lbl.configure(text=f"● {text}", foreground=color)
        self._append_log(text, "error" if state == "error" else "muted")

    def _tick(self) -> None:
        snap = self.hub.stats.snapshot()
        for key, var in self.stat_vars.items():
            if key == "uptime":
                secs = snap["uptime"] if self.hub.connected else 0
                var.set(f"{secs // 60:02d}:{secs % 60:02d}")
            else:
                var.set(f"{snap.get(key, 0):,}".replace(",", " "))
        self.after(1000, self._tick)

    # ---------- голоса ----------
    def _load_voices_async(self) -> None:
        def work():
            voices = russian_first(get_voices())
            self._ui_queue.put(("log", f"Голосов доступно: {len(voices)}"))
            self.after(0, lambda: self._apply_voices(voices))

        threading.Thread(target=work, name="klv-voices", daemon=True).start()

    def _apply_voices(self, voices) -> None:
        self.voices = voices
        labels = [display(v) for v in voices]
        for combo, key in ((self.voice_cb, "voice"), (self.voice_twitch_cb, "voice_twitch")):
            combo.configure(values=labels)
            want = self.settings.get(key)
            match = next((l for l in labels if l.endswith(want)), labels[0] if labels else "")
            combo.set(match)
        self.pv_voice.configure(values=labels)
        if labels:
            self.pv_voice.set(labels[0])

    # ---------- закрытие ----------
    def _on_close(self) -> None:
        try:
            self.overlay.stop()
            self.hub.shutdown()
            self.settings.save()
        finally:
            self.destroy()