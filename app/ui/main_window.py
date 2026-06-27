"""
main_window.py
==============
番茄钟主窗口（customtkinter + CTkTabview）。

包含 7 个 Tab：
    计时   - 倒计时 / 阶段切换 / 进度条 / 开始暂停重置跳过
    白噪音 - 4 首内置曲目 + 音量 + 外部音乐
    统计   - 今日 / 本周 / 本月 + 最近 7 天柱状图
    设置   - 时长微调 / 长休间隔 / 自动开始 / 悬浮窗 / 音乐路径
    待办   - CRUD + 自动保存
    休息   - 启动条目管理（exe / url / .lnk）
    日记   - Markdown 编辑（左侧日期列表 + 右侧正文）

启动 / 关闭生命周期：
    __init__ -> 装配 UI / 订阅引擎事件 / 启动时刷新统计与列表
    destroy -> 停止引擎、关闭悬浮窗、保存设置
"""
from __future__ import annotations

import datetime as dt
import os
import subprocess
import sys
import time
import webbrowser
from tkinter import filedialog, messagebox
from typing import Optional

import customtkinter as ctk

from ..core import database as db
from ..core.paths import DATA_DIR
from ..core.settings import (
    DEFAULT,
    Settings,
    load_settings,
    save_settings,
)
from ..core.sound import SoundPlayer, AMBIENT_TRACKS
from ..core.timer import Phase, PomodoroEngine, State
from . import theme as th
from .floating_window import FloatingWindow


# ---------------------------------------------------------------------------
# 阶段显示
# ---------------------------------------------------------------------------
PHASE_LABEL = {
    Phase.FOCUS:      "专注中",
    Phase.SHORT_BREAK:"短休",
    Phase.LONG_BREAK: "长休",
}
PHASE_COLOR = {
    Phase.FOCUS:      th.PALETTE["accent"],
    Phase.SHORT_BREAK:th.PALETTE["success"],
    Phase.LONG_BREAK: th.PALETTE["info"],
}


def _format_mmss(total_sec: int) -> str:
    total_sec = max(0, int(total_sec))
    return f"{total_sec // 60:02d}:{total_sec % 60:02d}"


class MainWindow(ctk.CTk):
    """番茄钟主窗口。"""

    # ------------------------------------------------------------------ init
    def __init__(self) -> None:
        super().__init__()

        # ---- 全局外观 ----
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")
        self.title("🍅 番茄钟 · TomatoClock")
        self.geometry("980x720")
        self.minsize(900, 640)

        # 主题色
        self.configure(fg_color=th.PALETTE["bg"])

        # ---- 状态/数据 ----
        self.settings: Settings = load_settings()
        self.player = SoundPlayer()
        self.player.set_volume(self.settings.ambient_volume)
        self.engine = PomodoroEngine(self.settings)
        self.floating: Optional[FloatingWindow] = None
        self._saved_session_started_at: Optional[int] = None

        # ---- 订阅引擎事件 ----
        self.engine.on("tick",          self._on_tick)
        self.engine.on("phase_change",  self._on_phase_change)
        self.engine.on("state_change",  self._on_state_change)
        self.engine.on("session_done",  self._on_session_done)
        self.engine.on("session_abort", self._on_session_abort)
        self.engine.on("pomodoro_done", self._on_pomodoro_done)

        # ---- 装配 UI ----
        self._build_header()
        self._build_tabs()
        self._build_status_bar()

        # 触发初始显示
        self._on_phase_change(self.engine.phase, self.engine.planned_sec)
        self._on_state_change(self.engine.state)
        self._on_tick(self.engine.remaining_sec, self.engine.planned_sec)
        self._refresh_stats()

        # 悬浮窗
        if self.settings.floating_window_enabled:
            self.after(200, self._open_floating)

        # 关闭钩子
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------------ UI
    def _build_header(self) -> None:
        head = ctk.CTkFrame(self, fg_color=th.PALETTE["bg_elevated"],
                            corner_radius=0, height=58)
        head.pack(fill="x", side="top")
        head.pack_propagate(False)

        ctk.CTkLabel(
            head, text="🍅  番茄钟", font=th.F_TITLE,
            text_color=th.PALETTE["text"],
        ).pack(side="left", padx=20)

        # 右侧：当前阶段 + 番茄计数
        right = ctk.CTkFrame(head, fg_color="transparent")
        right.pack(side="right", padx=20)

        self.lbl_phase_chip = ctk.CTkLabel(
            right, text="●  专注中", font=th.F_BIG_PHASE,
            text_color=th.PALETTE["accent"],
        )
        self.lbl_phase_chip.pack(side="right", padx=(12, 0))

        self.lbl_pomo_count = ctk.CTkLabel(
            right, text="🍅 0", font=th.F_BODY,
            text_color=th.PALETTE["text_dim"],
        )
        self.lbl_pomo_count.pack(side="right", padx=(0, 12))

    def _build_tabs(self) -> None:
        self.tabs = ctk.CTkTabview(
            self, fg_color=th.PALETTE["bg"],
            segmented_button_fg_color=th.PALETTE["bg_elevated"],
            segmented_button_selected_color=th.PALETTE["accent"],
            segmented_button_selected_hover_color="#ff8585",
            segmented_button_unselected_color=th.PALETTE["bg_card"],
            text_color=th.PALETTE["text"],
        )
        self.tabs.pack(fill="both", expand=True, padx=14, pady=(6, 6))

        self.tab_timer  = self.tabs.add("计时")
        self.tab_sound  = self.tabs.add("白噪音")
        self.tab_stats  = self.tabs.add("统计")
        self.tab_set    = self.tabs.add("设置")
        self.tab_todos  = self.tabs.add("待办")
        self.tab_break  = self.tabs.add("休息")
        self.tab_diary  = self.tabs.add("日记")

        self._build_timer_tab()
        self._build_sound_tab()
        self._build_stats_tab()
        self._build_settings_tab()

        # 来自 _insert_block.py 的 3 个 Tab 实现（mix-in 风格）
        build_todos_tab(self)
        build_break_tab(self)
        build_diary_tab(self)

    def _build_status_bar(self) -> None:
        bar = ctk.CTkFrame(self, fg_color=th.PALETTE["bg_elevated"],
                           height=26, corner_radius=0)
        bar.pack(side="bottom", fill="x")
        bar.pack_propagate(False)
        self.lbl_status = ctk.CTkLabel(
            bar, text="就绪", font=th.F_SMALL,
            text_color=th.PALETTE["text_dim"], anchor="w",
        )
        self.lbl_status.pack(side="left", padx=14)

    # ============================== 计时 Tab ==============================
    def _build_timer_tab(self) -> None:
        wrap = ctk.CTkFrame(self.tab_timer, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=20, pady=20)

        # 大倒计时
        self.lbl_time = ctk.CTkLabel(
            wrap, text="25:00", font=th.F_BIG,
            text_color=th.PALETTE["text"],
        )
        self.lbl_time.pack(pady=(40, 12))

        # 进度条
        self.progress = ctk.CTkProgressBar(
            wrap, height=10, corner_radius=6,
            progress_color=th.PALETTE["accent"],
            fg_color=th.PALETTE["bg_card"],
        )
        self.progress.pack(fill="x", padx=60, pady=(0, 24))
        self.progress.set(0)

        # 控制按钮
        btns = ctk.CTkFrame(wrap, fg_color="transparent")
        btns.pack()

        self.btn_start = ctk.CTkButton(
            btns, text="▶  开始", width=110, height=40, font=th.F_BUTTON,
            fg_color=th.PALETTE["accent"], hover_color="#ff8585",
            command=self._on_start,
        )
        self.btn_start.grid(row=0, column=0, padx=6)

        self.btn_pause = ctk.CTkButton(
            btns, text="⏸  暂停", width=110, height=40, font=th.F_BUTTON,
            fg_color=th.PALETTE["bg_card"], border_width=1,
            border_color=th.PALETTE["border"],
            text_color=th.PALETTE["text"], hover_color=th.PALETTE["border"],
            command=self._on_pause,
        )
        self.btn_pause.grid(row=0, column=1, padx=6)

        self.btn_reset = ctk.CTkButton(
            btns, text="↺  重置", width=110, height=40, font=th.F_BUTTON,
            fg_color=th.PALETTE["bg_card"], border_width=1,
            border_color=th.PALETTE["border"],
            text_color=th.PALETTE["text"], hover_color=th.PALETTE["border"],
            command=self._on_reset,
        )
        self.btn_reset.grid(row=0, column=2, padx=6)

        self.btn_skip = ctk.CTkButton(
            btns, text="⏭  跳过", width=110, height=40, font=th.F_BUTTON,
            fg_color=th.PALETTE["bg_card"], border_width=1,
            border_color=th.PALETTE["border"],
            text_color=th.PALETTE["text"], hover_color=th.PALETTE["border"],
            command=self._on_skip,
        )
        self.btn_skip.grid(row=0, column=3, padx=6)

    # ============================== 白噪音 Tab ==============================
    def _build_sound_tab(self) -> None:
        wrap = ctk.CTkFrame(self.tab_sound, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=20, pady=20)

        ctk.CTkLabel(
            wrap, text="🌧  白噪音", font=th.F_HEADING,
            text_color=th.PALETTE["text"], anchor="w",
        ).pack(fill="x", pady=(4, 12))

        # 曲目按钮区（用 grid 平铺）
        grid = ctk.CTkFrame(wrap, fg_color="transparent")
        grid.pack(fill="x", pady=(0, 18))

        self._ambient_buttons: dict[str, ctk.CTkButton] = {}
        icons = {"rain": "🌧", "ocean": "🌊", "cafe": "☕", "fire": "🔥"}
        labels = {"rain": "雨声", "ocean": "海浪", "cafe": "咖啡馆", "fire": "篝火"}

        available = self.player.available_tracks
        col = 0
        for tid, fname in AMBIENT_TRACKS.items():
            exists = tid in available
            text = f"{icons.get(tid, '♪')} {labels.get(tid, tid)}\n"
            text += ("就绪" if exists else "未找到音频")
            b = ctk.CTkButton(
                grid, text=text, width=170, height=72, font=th.F_BUTTON,
                fg_color=(th.PALETTE["accent"] if False else th.PALETTE["bg_card"]),
                border_width=1, border_color=th.PALETTE["border"],
                text_color=th.PALETTE["text"],
                hover_color=th.PALETTE["border"],
                state=("normal" if exists else "disabled"),
                command=(lambda t=tid: self._toggle_ambient(t)),
            )
            b.grid(row=0, column=col, padx=8, pady=8, sticky="nsew")
            self._ambient_buttons[tid] = b
            col += 1
        for c in range(col):
            grid.columnconfigure(c, weight=1)

        # 音量滑块
        ctk.CTkLabel(
            wrap, text="音量", font=th.F_BODY,
            text_color=th.PALETTE["text_dim"], anchor="w",
        ).pack(fill="x", pady=(12, 4))
        self.var_ambient_vol = ctk.DoubleVar(value=self.settings.ambient_volume)
        self.slider_ambient = ctk.CTkSlider(
            wrap, from_=0.0, to=1.0, number_of_steps=20,
            variable=self.var_ambient_vol,
            progress_color=th.PALETTE["accent"],
            button_color=th.PALETTE["accent"],
            command=self._on_ambient_volume,
        )
        self.slider_ambient.pack(fill="x", padx=20)

        # 外部音乐
        ctk.CTkLabel(
            wrap, text="外部音乐", font=th.F_BODY,
            text_color=th.PALETTE["text_dim"], anchor="w",
        ).pack(fill="x", pady=(20, 4))

        self.var_music_path = ctk.StringVar(value=self.settings.music_app_path)
        path_row = ctk.CTkFrame(wrap, fg_color="transparent")
        path_row.pack(fill="x", padx=20)

        entry = ctk.CTkEntry(
            path_row, textvariable=self.var_music_path,
            placeholder_text=r"例如 C:\Program Files\Spotify\Spotify.exe",
            height=34, font=th.F_BODY,
            fg_color=th.PALETTE["bg_card"], border_color=th.PALETTE["border"],
            text_color=th.PALETTE["text"],
        )
        entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        entry.bind("<FocusOut>", lambda _e: self._on_music_path_change())

        ctk.CTkButton(
            path_row, text="📁", width=40, height=34, font=th.F_BUTTON,
            fg_color=th.PALETTE["bg_card"], border_width=1,
            border_color=th.PALETTE["border"], text_color=th.PALETTE["text"],
            command=self._pick_music_path,
        ).pack(side="left", padx=6)

        ctk.CTkButton(
            path_row, text="🎵  启动", width=110, height=34, font=th.F_BUTTON,
            fg_color=th.PALETTE["info"], hover_color="#7ab6fb",
            text_color="#0a1a30",
            command=self._launch_music_app,
        ).pack(side="left")

    # ============================== 统计 Tab ==============================
    def _build_stats_tab(self) -> None:
        wrap = ctk.CTkFrame(self.tab_stats, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=20, pady=20)

        top = ctk.CTkFrame(wrap, fg_color="transparent")
        top.pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(
            top, text="📊  专注统计", font=th.F_HEADING,
            text_color=th.PALETTE["text"], anchor="w",
        ).pack(side="left")
        ctk.CTkButton(
            top, text="🔄  刷新", width=100, height=30, font=th.F_BODY,
            fg_color=th.PALETTE["bg_card"], border_width=1,
            border_color=th.PALETTE["border"], text_color=th.PALETTE["text"],
            command=self._refresh_stats,
        ).pack(side="right")

        # 4 张卡片
        cards = ctk.CTkFrame(wrap, fg_color="transparent")
        cards.pack(fill="x", pady=(8, 16))
        self._stat_cards = {}
        for col, (scope, title) in enumerate([
            ("today", "今日"),
            ("week",  "本周"),
            ("month", "本月"),
        ]):
            card = ctk.CTkFrame(
                cards, fg_color=th.PALETTE["bg_elevated"],
                corner_radius=12, border_width=1,
                border_color=th.PALETTE["border"],
            )
            card.grid(row=0, column=col, padx=8, sticky="nsew")
            cards.columnconfigure(col, weight=1)
            ctk.CTkLabel(
                card, text=title, font=th.F_BODY,
                text_color=th.PALETTE["text_dim"],
            ).pack(pady=(14, 0))
            self._stat_cards[scope] = {
                "frame": card,
                "time": ctk.CTkLabel(
                    card, text="00:00", font=th.font(36, "bold"),
                    text_color=th.PALETTE["text"],
                ),
                "pomo": ctk.CTkLabel(
                    card, text="🍅 0 / 0", font=th.F_BODY,
                    text_color=th.PALETTE["accent"],
                ),
            }
            self._stat_cards[scope]["time"].pack(pady=(2, 0))
            self._stat_cards[scope]["pomo"].pack(pady=(0, 14))

        # 7 日柱状图
        chart_box = ctk.CTkFrame(
            wrap, fg_color=th.PALETTE["bg_elevated"],
            corner_radius=12, border_width=1,
            border_color=th.PALETTE["border"],
        )
        chart_box.pack(fill="both", expand=True, pady=(8, 0))
        ctk.CTkLabel(
            chart_box, text="最近 7 天专注分钟", font=th.F_HEADING,
            text_color=th.PALETTE["text"], anchor="w",
        ).pack(fill="x", padx=16, pady=(14, 6))

        self.chart_canvas = ctk.CTkCanvas(
            chart_box, height=220,
            bg=th.PALETTE["bg_elevated"], highlightthickness=0,
        )
        self.chart_canvas.pack(fill="both", expand=True, padx=16, pady=(0, 14))

    # ============================== 设置 Tab ==============================
    def _build_settings_tab(self) -> None:
        wrap = ctk.CTkScrollableFrame(self.tab_set, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=20, pady=20)

        ctk.CTkLabel(
            wrap, text="⚙  设置", font=th.F_HEADING,
            text_color=th.PALETTE["text"], anchor="w",
        ).pack(fill="x", pady=(0, 14))

        # 数值变量
        self.var_focus   = ctk.IntVar(value=self.settings.focus_minutes)
        self.var_short   = ctk.IntVar(value=self.settings.short_break_minutes)
        self.var_long    = ctk.IntVar(value=self.settings.long_break_minutes)
        self.var_longint = ctk.IntVar(value=self.settings.long_break_interval)
        self.var_auto_br = ctk.BooleanVar(value=self.settings.auto_start_break)
        self.var_auto_fo = ctk.BooleanVar(value=self.settings.auto_start_focus)
        self.var_floating= ctk.BooleanVar(value=self.settings.floating_window_enabled)

        rows = [
            ("专注时长 (分钟)", self.var_focus,   5, 90),
            ("短休时长 (分钟)", self.var_short,   1, 30),
            ("长休时长 (分钟)", self.var_long,    5, 60),
            ("长休间隔 (番茄数)", self.var_longint, 2, 10),
        ]
        for label, var, lo, hi in rows:
            r = ctk.CTkFrame(wrap, fg_color=th.PALETTE["bg_elevated"],
                             corner_radius=10)
            r.pack(fill="x", pady=4)
            ctk.CTkLabel(
                r, text=label, font=th.F_BODY,
                text_color=th.PALETTE["text"], anchor="w",
            ).pack(side="left", padx=14, pady=10)
            ctk.CTkButton(
                r, text="−", width=36, height=30, font=th.F_BUTTON,
                fg_color=th.PALETTE["bg_card"], border_width=1,
                border_color=th.PALETTE["border"], text_color=th.PALETTE["text"],
                command=lambda v=var, l=lo: v.set(max(l, v.get() - 1)),
            ).pack(side="right", padx=(4, 8), pady=8)
            ctk.CTkLabel(
                r, textvariable=var, font=th.F_BIG_PHASE, width=50,
                text_color=th.PALETTE["accent"],
            ).pack(side="right", padx=(0, 4), pady=8)
            ctk.CTkButton(
                r, text="＋", width=36, height=30, font=th.F_BUTTON,
                fg_color=th.PALETTE["bg_card"], border_width=1,
                border_color=th.PALETTE["border"], text_color=th.PALETTE["text"],
                command=lambda v=var, h=hi: v.set(min(h, v.get() + 1)),
            ).pack(side="right", padx=4, pady=8)

        # 开关
        for label, var in [
            ("专注结束自动开始休息", self.var_auto_br),
            ("休息结束自动开始专注", self.var_auto_fo),
            ("开启悬浮窗（推荐 Win11 22H2+）", self.var_floating),
        ]:
            row = ctk.CTkFrame(wrap, fg_color=th.PALETTE["bg_elevated"],
                               corner_radius=10)
            row.pack(fill="x", pady=4)
            ctk.CTkLabel(
                row, text=label, font=th.F_BODY,
                text_color=th.PALETTE["text"], anchor="w",
            ).pack(side="left", padx=14, pady=10)
            ctk.CTkSwitch(
                row, text="", variable=var, width=46,
                progress_color=th.PALETTE["accent"],
                command=self._on_floating_toggle,
            ).pack(side="right", padx=14)

        # 保存按钮
        ctk.CTkButton(
            wrap, text="💾  保存设置", height=42, font=th.F_BUTTON,
            fg_color=th.PALETTE["success"], hover_color="#6ee7a0",
            text_color="#0a2a14",
            command=self._on_save_settings,
        ).pack(fill="x", pady=(20, 6))

    # ------------------------------------------------------------------ 引擎事件
    def _on_tick(self, remaining_sec: int, planned_sec: int) -> None:
        self.lbl_time.configure(text=_format_mmss(remaining_sec))
        if planned_sec > 0:
            ratio = max(0.0, min(1.0, 1.0 - remaining_sec / planned_sec))
        else:
            ratio = 0.0
        self.progress.set(ratio)
        # 同步悬浮窗
        if self.floating is not None:
            try:
                self.floating.update_time(
                    _format_mmss(remaining_sec),
                    PHASE_LABEL[self.engine.phase],
                )
            except Exception:
                pass

    def _on_phase_change(self, phase: Phase, planned_sec: int) -> None:
        text = PHASE_LABEL.get(phase, "")
        color = PHASE_COLOR.get(phase, th.PALETTE["text"])
        self.lbl_phase_chip.configure(text=f"●  {text}", text_color=color)
        self.progress.configure(progress_color=color)
        if self.floating is not None:
            try:
                self.floating.update_phase(text, color)
            except Exception:
                pass

    def _on_state_change(self, state: State) -> None:
        # IDLE / RUNNING / PAUSED
        is_running = (state == State.RUNNING)
        is_paused  = (state == State.PAUSED)
        self.btn_start.configure(
            text=("▶  继续" if is_paused else "▶  开始"),
            state=("disabled" if is_running else "normal"),
        )
        self.btn_pause.configure(
            state=("normal" if is_running else "disabled"),
        )

    def _on_session_done(self, phase: Phase, duration: int, planned: int, completed: bool) -> None:
        # 仅记录 focus session
        if phase == Phase.FOCUS:
            try:
                db.insert_session(
                    started_at=int(time.time() - duration),
                    ended_at=int(time.time()),
                    duration_sec=int(duration),
                    planned_sec=int(planned),
                    completed=bool(completed),
                    phase="focus",
                )
            except Exception as e:
                print(f"[db] insert_session failed: {e}")
        # 提示音
        try:
            self.player.play_alert("chime.wav")
        except Exception:
            pass

    def _on_session_abort(self, phase: Phase, duration: int, planned: int) -> None:
        if phase == Phase.FOCUS and duration >= 5:
            try:
                db.insert_session(
                    started_at=int(time.time() - duration),
                    ended_at=int(time.time()),
                    duration_sec=int(duration),
                    planned_sec=int(planned),
                    completed=False,
                    phase="focus",
                )
            except Exception:
                pass

    def _on_pomodoro_done(self, count: int) -> None:
        self.lbl_pomo_count.configure(text=f"🍅 {count}")
        if self.floating is not None:
            try:
                self.floating.flash()
            except Exception:
                pass

    # ------------------------------------------------------------------ 计时按钮
    def _on_start(self) -> None:
        self.engine.start()
        self._set_status("已开始")

    def _on_pause(self) -> None:
        self.engine.pause()
        self._set_status("已暂停")

    def _on_reset(self) -> None:
        self.engine.reset(abort=True)
        self.lbl_pomo_count.configure(text="🍅 0")
        self._set_status("已重置")

    def _on_skip(self) -> None:
        self.engine.skip()
        self._set_status("已跳到下一阶段")

    # ------------------------------------------------------------------ 白噪音
    def _refresh_ambient_highlight(self) -> None:
        cur = self.player.current_track()
        for tid, btn in self._ambient_buttons.items():
            if tid == cur:
                btn.configure(fg_color=th.PALETTE["accent"],
                              hover_color="#ff8585")
            else:
                btn.configure(fg_color=th.PALETTE["bg_card"],
                              hover_color=th.PALETTE["border"])

    def _toggle_ambient(self, track_id: str) -> None:
        if track_id not in self.player.available_tracks:
            messagebox.showwarning(
                "找不到音频",
                f"未找到 {track_id}.wav，请把文件放到 assets/sounds/ambient/。",
            )
            return
        self.player.toggle_ambient(track_id)
        self._refresh_ambient_highlight()
        if self.player.is_playing():
            self._set_status(f"正在播放：{track_id}")
        else:
            self._set_status("白噪音已停止")

    def _on_ambient_volume(self, value: float) -> None:
        self.player.set_volume(float(value))
        self.settings.ambient_volume = float(value)
        try:
            save_settings(self.settings)
        except Exception:
            pass

    def _on_music_path_change(self) -> None:
        self.settings.music_app_path = self.var_music_path.get().strip()
        try:
            save_settings(self.settings)
        except Exception:
            pass

    def _pick_music_path(self) -> None:
        path = filedialog.askopenfilename(
            title="选择音乐软件可执行文件",
            filetypes=[("可执行", "*.exe *.lnk"), ("所有文件", "*.*")],
        )
        if path:
            self.var_music_path.set(path)
            self._on_music_path_change()

    def _launch_music_app(self) -> None:
        path = self.var_music_path.get().strip()
        if not path:
            messagebox.showinfo(
                "提示",
                "请先在上方填写音乐软件路径，然后再次点击。\n"
                "也可以直接在 data/settings.json 里改 music_app_path。",
            )
            return
        try:
            if sys.platform == "win32":
                os.startfile(path)  # type: ignore[attr-defined]
            else:
                subprocess.Popen([path], close_fds=True)
            self._set_status("已启动外部音乐软件")
        except Exception as e:
            messagebox.showerror("启动失败", str(e))

    # ------------------------------------------------------------------ 统计
    def _refresh_stats(self) -> None:
        for scope in ("today", "week", "month"):
            try:
                s = db.aggregate(scope)
            except Exception as e:
                print(f"[stats] aggregate({scope}) failed: {e}")
                continue
            cards = self._stat_cards[scope]
            mm = s.total_focus_sec // 60
            ss = s.total_focus_sec % 60
            cards["time"].configure(text=f"{mm:02d}:{ss:02d}")
            cards["pomo"].configure(text=f"🍅 {s.pomodoro_count}  ·  共 {s.session_count} 次")
        self._draw_chart()

    def _draw_chart(self) -> None:
        c = self.chart_canvas
        try:
            c.delete("all")
        except Exception:
            return
        try:
            rows = db.daily_focus_seconds(days=7)
        except Exception as e:
            print(f"[stats] daily_focus_seconds failed: {e}")
            return

        w = max(1, c.winfo_width())
        h = max(1, c.winfo_height())
        if w < 60 or h < 60:
            # 还没布局完成，延迟重画
            self.after(120, self._draw_chart)
            return
        pad_l, pad_r, pad_t, pad_b = 30, 16, 14, 26
        cw = w - pad_l - pad_r
        ch = h - pad_t - pad_b
        max_sec = max((sec for _, sec in rows), default=0) or 1

        # 轴线
        c.create_line(pad_l, pad_t + ch, pad_l + cw, pad_t + ch,
                      fill=th.PALETTE["border"])
        c.create_line(pad_l, pad_t, pad_l, pad_t + ch,
                      fill=th.PALETTE["border"])

        bar_w = cw / max(1, len(rows)) * 0.6
        gap   = cw / max(1, len(rows)) * 0.4
        for i, (d, sec) in enumerate(rows):
            x0 = pad_l + i * (bar_w + gap) + gap / 2
            x1 = x0 + bar_w
            bh = (sec / max_sec) * (ch - 4)
            y0 = pad_t + ch - bh
            c.create_rectangle(x0, y0, x1, pad_t + ch,
                               fill=th.PALETTE["accent"], outline="")
            # 数值
            label = f"{sec // 60}m" if sec >= 60 else f"{sec}s"
            c.create_text((x0 + x1) / 2, y0 - 4, text=label,
                          fill=th.PALETTE["text"], font=("Segoe UI", 9))
            # 日期（取 MM-DD）
            try:
                mmdd = dt.datetime.strptime(d, "%Y-%m-%d").strftime("%m-%d")
            except Exception:
                mmdd = d
            c.create_text((x0 + x1) / 2, pad_t + ch + 12, text=mmdd,
                          fill=th.PALETTE["text_dim"], font=("Segoe UI", 9))

    # ------------------------------------------------------------------ 设置
    def _on_floating_toggle(self) -> None:
        if self.var_floating.get():
            self._open_floating()
        else:
            self._close_floating()

    def _open_floating(self) -> None:
        if self.floating is not None:
            try:
                self.floating.destroy()
            except Exception:
                pass
        try:
            self.floating = FloatingWindow(self, alpha=self.settings.floating_alpha)
        except Exception as e:
            print(f"[floating] create failed: {e}")
            self.floating = None
            self.var_floating.set(False)

    def _close_floating(self) -> None:
        if self.floating is not None:
            try:
                self.floating.destroy()
            except Exception:
                pass
            self.floating = None

    def _on_save_settings(self) -> None:
        self.settings.focus_minutes = int(self.var_focus.get())
        self.settings.short_break_minutes = int(self.var_short.get())
        self.settings.long_break_minutes = int(self.var_long.get())
        self.settings.long_break_interval = int(self.var_longint.get())
        self.settings.auto_start_break = bool(self.var_auto_br.get())
        self.settings.auto_start_focus = bool(self.var_auto_fo.get())
        # floating 在 _on_floating_toggle 里即时生效
        try:
            save_settings(self.settings)
        except Exception as e:
            messagebox.showerror("保存失败", str(e))
            return
        self._set_status("设置已保存")
        messagebox.showinfo("保存成功", "设置已写入 data/settings.json。")

    # ------------------------------------------------------------------ 状态栏 / 关闭
    def _set_status(self, text: str) -> None:
        try:
            self.lbl_status.configure(text=text)
        except Exception:
            pass

    def _on_close(self) -> None:
        # 优雅关闭
        try:
            self.engine.reset(abort=False)
        except Exception:
            pass
        try:
            self._close_floating()
        except Exception:
            pass
        try:
            self.player.shutdown()
        except Exception:
            pass
        try:
            save_settings(self.settings)
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass


# =============================================================================
# 以下 3 个 Tab 实现（待办 / 休息 / 日记）来自 _insert_block.py —— 已合并
# =============================================================================

# ---------------------------------------------------------------------------
# 待办 Tab
# ---------------------------------------------------------------------------
def build_todos_tab(self):
    """在 self.tab_todos 上搭建待办 UI。"""
    top = ctk.CTkFrame(self.tab_todos, fg_color="transparent")
    top.pack(fill="x", padx=16, pady=(12, 4))

    self.var_new_todo = ctk.StringVar()
    entry = ctk.CTkEntry(
        top, textvariable=self.var_new_todo,
        placeholder_text="输入待办，回车添加…",
        height=36, font=th.F_BODY,
        fg_color=th.PALETTE["bg_elevated"],
        border_color=th.PALETTE["border"],
        text_color=th.PALETTE["text"],
    )
    entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
    entry.bind("<Return>", lambda _e: self._on_add_todo())

    ctk.CTkButton(
        top, text="添加", width=72, height=36,
        font=th.F_BUTTON,
        fg_color=th.PALETTE["accent"],
        hover_color="#ff8585",
        command=self._on_add_todo,
    ).pack(side="left")

    # 工具栏
    bar = ctk.CTkFrame(self.tab_todos, fg_color="transparent")
    bar.pack(fill="x", padx=16, pady=(4, 2))
    self.lbl_todo_count = ctk.CTkLabel(
        bar, text="0 项",
        font=th.F_SMALL, text_color=th.PALETTE["text_dim"],
    )
    self.lbl_todo_count.pack(side="left")
    ctk.CTkButton(
        bar, text="清除已完成", width=90, height=26,
        font=th.F_BODY,
        fg_color=th.PALETTE["bg_elevated"],
        border_width=1, border_color=th.PALETTE["border"],
        text_color=th.PALETTE["text"],
        command=self._on_clear_done_todos,
    ).pack(side="right")

    # 滚动列表
    self.todo_scroll = ctk.CTkScrollableFrame(
        self.tab_todos,
        fg_color=th.PALETTE["bg_elevated"],
        corner_radius=10,
    )
    self.todo_scroll.pack(fill="both", expand=True, padx=16, pady=(2, 12))

    self._todo_vars = {}
    self.refresh_todos()


def refresh_todos(self):
    for w in self.todo_scroll.winfo_children():
        w.destroy()
    self._todo_vars.clear()

    rows = db.list_todos(include_done=True)
    self.lbl_todo_count.configure(
        text=f"{sum(1 for r in rows if not r.done)} / {len(rows)} 项"
    )
    if not rows:
        ctk.CTkLabel(
            self.todo_scroll, text="还没有待办。输入一条开始吧 ✍️",
            font=th.F_BODY, text_color=th.PALETTE["text_dim"],
        ).pack(pady=20)
        return

    for r in rows:
        row = ctk.CTkFrame(self.todo_scroll, fg_color="transparent")
        row.pack(fill="x", padx=4, pady=2)

        var = ctk.BooleanVar(value=bool(r.done))
        ctk.CTkCheckBox(
            row, text="", variable=var, width=24,
            fg_color=th.PALETTE["accent"],
            command=lambda rid=r.id, v=var: self._on_toggle_todo(rid, v),
        ).pack(side="left", padx=(4, 6))

        lbl = ctk.CTkLabel(
            row, text=r.text, font=th.F_BODY,
            text_color=th.PALETTE["text_dim"] if r.done else th.PALETTE["text"],
            anchor="w", wraplength=320,
        )
        lbl.pack(side="left", fill="x", expand=True)
        if r.done:
            try:
                lbl.configure(font=("Segoe UI", 13, "overstrike"))
            except Exception:
                pass

        ctk.CTkButton(
            row, text="×", width=28, height=28,
            font=th.F_BODY,
            fg_color=th.PALETTE["bg_card"],
            border_width=1, border_color=th.PALETTE["border"],
            text_color=th.PALETTE["text_dim"],
            command=lambda rid=r.id: self._on_delete_todo(rid),
        ).pack(side="right", padx=4)

        self._todo_vars[r.id] = (var, row)


def _on_add_todo(self):
    text = self.var_new_todo.get().strip()
    if not text:
        return
    db.add_todo(text)
    self.var_new_todo.set("")
    self.refresh_todos()


def _on_toggle_todo(self, todo_id: int, var):
    db.toggle_todo(todo_id, bool(var.get()))
    self.refresh_todos()


def _on_delete_todo(self, todo_id: int):
    db.delete_todo(todo_id)
    self.refresh_todos()


def _on_clear_done_todos(self):
    n = db.clear_done_todos()
    if n == 0:
        messagebox.showinfo("提示", "没有已完成项可清除。")
        return
    self.refresh_todos()


# ---------------------------------------------------------------------------
# 休息 Tab —— 条目管理 + 启动
# ---------------------------------------------------------------------------
def build_break_tab(self):
    info = ctk.CTkLabel(
        self.tab_break,
        text="休息时的去处：可以是 .exe / .lnk 路径，也可以是 http(s):// 链接。\n"
             "点击条目会直接启动/打开。",
        font=th.F_SMALL, text_color=th.PALETTE["text_dim"],
        justify="left", anchor="w",
    )
    info.pack(fill="x", padx=16, pady=(12, 4))

    add_box = ctk.CTkFrame(self.tab_break, fg_color=th.PALETTE["bg_elevated"],
                           corner_radius=10)
    add_box.pack(fill="x", padx=16, pady=4)

    self.var_b_title = ctk.StringVar()
    self.var_b_target = ctk.StringVar()
    self.var_b_note = ctk.StringVar()

    def _labeled_entry(parent, label, var, ph, row):
        ctk.CTkLabel(
            parent, text=label, font=th.F_BODY,
            text_color=th.PALETTE["text_dim"], width=60, anchor="e",
        ).grid(row=row, column=0, sticky="e", padx=(8, 6), pady=4)
        e = ctk.CTkEntry(
            parent, textvariable=var, placeholder_text=ph,
            height=30, font=th.F_BODY,
            fg_color=th.PALETTE["bg_card"],
            border_color=th.PALETTE["border"],
            text_color=th.PALETTE["text"],
        )
        e.grid(row=row, column=1, columnspan=2, sticky="ew", padx=(0, 8), pady=4)

    _labeled_entry(add_box, "标题", self.var_b_title, "例如：刷 B 站", 0)
    _labeled_entry(add_box, "目标", self.var_b_target,
                   r"C:\...\app.exe  或  https://...", 1)
    _labeled_entry(add_box, "备注", self.var_b_note, "可选", 2)

    btn_row = ctk.CTkFrame(add_box, fg_color="transparent")
    btn_row.grid(row=3, column=0, columnspan=3, sticky="ew", padx=8, pady=(4, 8))
    ctk.CTkButton(
        btn_row, text="📁 选 .exe", width=90, height=30,
        font=th.F_BODY,
        fg_color=th.PALETTE["bg_card"],
        border_width=1, border_color=th.PALETTE["border"],
        text_color=th.PALETTE["text"],
        command=self._on_break_pick_file,
    ).pack(side="left", padx=(0, 6))
    ctk.CTkButton(
        btn_row, text="🌐 当作 URL", width=90, height=30,
        font=th.F_BODY,
        fg_color=th.PALETTE["bg_card"],
        border_width=1, border_color=th.PALETTE["border"],
        text_color=th.PALETTE["text"],
        command=self._on_break_use_url,
    ).pack(side="left", padx=6)
    ctk.CTkButton(
        btn_row, text="＋ 添加", width=80, height=30,
        font=th.F_BUTTON,
        fg_color=th.PALETTE["accent"],
        hover_color="#ff8585",
        command=self._on_break_add,
    ).pack(side="right")

    add_box.columnconfigure(1, weight=1)

    self.break_scroll = ctk.CTkScrollableFrame(
        self.tab_break,
        fg_color=th.PALETTE["bg_elevated"],
        corner_radius=10,
    )
    self.break_scroll.pack(fill="both", expand=True, padx=16, pady=(4, 12))

    self.refresh_break_items()


def refresh_break_items(self):
    for w in self.break_scroll.winfo_children():
        w.destroy()

    items = db.list_break_items()
    if not items:
        ctk.CTkLabel(
            self.break_scroll, text="还没有条目。在上方添加一个吧 ☕",
            font=th.F_BODY, text_color=th.PALETTE["text_dim"],
        ).pack(pady=20)
        return

    for it in items:
        is_url = it.target.lower().startswith(("http://", "https://"))
        row = ctk.CTkFrame(self.break_scroll, fg_color=th.PALETTE["bg_card"],
                           corner_radius=10, border_width=1,
                           border_color=th.PALETTE["border"])
        row.pack(fill="x", padx=4, pady=4)

        left = ctk.CTkFrame(row, fg_color="transparent")
        left.pack(side="left", fill="both", expand=True, padx=10, pady=8)

        title = ctk.CTkLabel(
            left, text=it.title, font=th.F_HEADING,
            text_color=th.PALETTE["text"], anchor="w",
        )
        title.pack(fill="x")

        sub_text = it.target + (f"   ·  {it.note}" if it.note else "")
        ctk.CTkLabel(
            left, text=sub_text, font=th.F_SMALL,
            text_color=th.PALETTE["text_dim"], anchor="w",
            wraplength=320,
        ).pack(fill="x")

        ctk.CTkButton(
            row, text="🌐 打开" if is_url else "▶ 启动",
            width=80, height=36, font=th.F_BUTTON,
            fg_color=th.PALETTE["info"],
            hover_color="#7ab6fb",
            text_color="#0a1a30",
            command=lambda t=it.target, tt=it.title: self._on_break_open(t, tt),
        ).pack(side="right", padx=8)

        ctk.CTkButton(
            row, text="×", width=28, height=28,
            font=th.F_BODY,
            fg_color="transparent",
            border_width=1, border_color=th.PALETTE["border"],
            text_color=th.PALETTE["text_dim"],
            command=lambda iid=it.id: self._on_break_delete(iid),
        ).pack(side="right", padx=4)


def _on_break_pick_file(self):
    path = filedialog.askopenfilename(
        title="选择软件可执行文件 / 快捷方式",
        filetypes=[("可执行/快捷", "*.exe *.lnk"), ("所有文件", "*.*")],
    )
    if path:
        self.var_b_target.set(path)
        if not self.var_b_title.get().strip():
            self.var_b_title.set(os.path.splitext(os.path.basename(path))[0])


def _on_break_use_url(self):
    url = self.var_b_target.get().strip()
    if not url:
        url = "https://"
    self.var_b_target.set(url)


def _on_break_add(self):
    title = self.var_b_title.get().strip()
    target = self.var_b_target.get().strip()
    note = self.var_b_note.get().strip()
    if not title or not target:
        messagebox.showwarning("提示", "标题和目标都必须填写。")
        return
    db.add_break_item(title, target, note)
    self.var_b_title.set("")
    self.var_b_target.set("")
    self.var_b_note.set("")
    self.refresh_break_items()


def _on_break_delete(self, item_id: int):
    if not messagebox.askyesno("确认", "删除这个休息条目？"):
        return
    db.delete_break_item(item_id)
    self.refresh_break_items()


def _on_break_open(self, target: str, title: str):
    target = target.strip()
    try:
        if target.lower().startswith(("http://", "https://")):
            webbrowser.open(target)
            return
        if not os.path.exists(target):
            # .lnk 可能指向 UAC 保护目录，尝试用 WScript.Shell 解析
            if target.lower().endswith(".lnk") and sys.platform == "win32":
                try:
                    import win32com.client  # type: ignore
                    shell = win32com.client.Dispatch("WScript.Shell")
                    real = shell.CreateShortCut(target).Targetpath
                    if real and os.path.exists(real):
                        os.startfile(real)  # type: ignore[attr-defined]
                        return
                except Exception:
                    pass
            messagebox.showerror("路径无效", f"找不到：\n{target}")
            return
        if sys.platform == "win32":
            os.startfile(target)  # type: ignore[attr-defined]
        else:
            subprocess.Popen([target], close_fds=True)
    except Exception as e:
        messagebox.showerror("启动失败", f"{title}\n\n{e}")


# ---------------------------------------------------------------------------
# 日记 Tab —— Markdown 文件读写
# ---------------------------------------------------------------------------
def build_diary_tab(self):
    outer = ctk.CTkFrame(self.tab_diary, fg_color="transparent")
    outer.pack(fill="both", expand=True, padx=12, pady=12)

    left = ctk.CTkFrame(outer, fg_color=th.PALETTE["bg_elevated"],
                        corner_radius=10, width=170)
    left.pack(side="left", fill="y", padx=(0, 8))
    left.pack_propagate(False)

    head = ctk.CTkFrame(left, fg_color="transparent")
    head.pack(fill="x", padx=10, pady=10)
    ctk.CTkLabel(
        head, text="日记", font=th.F_HEADING,
        text_color=th.PALETTE["text"],
    ).pack(side="left")
    ctk.CTkButton(
        head, text="＋ 今天", width=70, height=26,
        font=th.F_BODY,
        fg_color=th.PALETTE["accent"],
        hover_color="#ff8585",
        command=self._on_diary_new_today,
    ).pack(side="right")

    self.diary_list = ctk.CTkScrollableFrame(
        left, fg_color=th.PALETTE["bg_card"],
    )
    self.diary_list.pack(fill="both", expand=True, padx=8, pady=(0, 8))

    right = ctk.CTkFrame(outer, fg_color=th.PALETTE["bg_elevated"],
                         corner_radius=10)
    right.pack(side="left", fill="both", expand=True)

    head_r = ctk.CTkFrame(right, fg_color="transparent")
    head_r.pack(fill="x", padx=10, pady=8)

    self.lbl_diary_date = ctk.CTkLabel(
        head_r, text="（未选择）",
        font=th.font(15, "bold"), text_color=th.PALETTE["text"],
    )
    self.lbl_diary_date.pack(side="left")

    ctk.CTkButton(
        head_r, text="💾 保存", width=80, height=28,
        font=th.F_BUTTON,
        fg_color=th.PALETTE["success"],
        hover_color="#6ee7a0",
        text_color="#0a2a14",
        command=self._on_diary_save,
    ).pack(side="right", padx=(4, 0))
    ctk.CTkButton(
        head_r, text="📂 打开文件夹", width=100, height=28,
        font=th.F_BODY,
        fg_color=th.PALETTE["bg_card"],
        border_width=1, border_color=th.PALETTE["border"],
        text_color=th.PALETTE["text"],
        command=self._on_diary_open_folder,
    ).pack(side="right", padx=4)

    self.var_diary_title = ctk.StringVar()
    ctk.CTkEntry(
        right, textvariable=self.var_diary_title,
        placeholder_text="标题（可选）",
        height=30, font=th.F_BODY,
        fg_color=th.PALETTE["bg_card"],
        border_color=th.PALETTE["border"],
        text_color=th.PALETTE["text"],
    ).pack(fill="x", padx=10, pady=(0, 6))

    self.txt_diary = ctk.CTkTextbox(
        right,
        font=("Consolas", 12),
        fg_color=th.PALETTE["bg_card"],
        text_color=th.PALETTE["text"],
        border_width=1, border_color=th.PALETTE["border"],
        corner_radius=8,
        wrap="word",
    )
    self.txt_diary.pack(fill="both", expand=True, padx=10, pady=(0, 10))
    self.txt_diary.insert(
        "0.0",
        "# 标题\n\n今天专注了 X 个番茄。主要完成了：\n\n- \n- \n\n明日计划：\n",
    )

    self._current_diary_date = None
    self.refresh_diary_list()


def refresh_diary_list(self):
    for w in self.diary_list.winfo_children():
        w.destroy()

    rows = db.list_diaries(limit=120)
    if not rows:
        ctk.CTkLabel(
            self.diary_list, text="还没有日记。\n点“＋ 今天”开始。",
            font=th.F_SMALL, text_color=th.PALETTE["text_dim"],
            justify="center",
        ).pack(pady=20)
        return

    for r in rows:
        sub = r.title or ""
        if len(sub) > 14:
            sub = sub[:14] + "…"
        b = ctk.CTkButton(
            self.diary_list,
            text=f"{r.date}\n{sub}" if sub else r.date,
            font=th.F_BODY, height=44, anchor="w",
            fg_color=th.PALETTE["bg_card"] if r.date != self._current_diary_date
                    else th.PALETTE["accent_dim"],
            hover_color=th.PALETTE["border"],
            text_color=th.PALETTE["text"],
            command=lambda d=r.date: self._on_diary_select(d),
        )
        b.pack(fill="x", padx=4, pady=2)


def _on_diary_select(self, date_str: str):
    try:
        self._current_diary_date = date_str
        meta = db.get_diary(date_str)
        self.lbl_diary_date.configure(text=date_str)
        self.var_diary_title.set(meta.title if meta else "")
        body = db.read_diary_body(meta.file_path) if meta else ""
        self.txt_diary.delete("0.0", "end")
        if body:
            self.txt_diary.insert("0.0", body)
        self.refresh_diary_list()
    except Exception as e:
        import traceback; traceback.print_exc()
        messagebox.showerror("打开日记失败", f"{type(e).__name__}: {e}")


def _on_diary_new_today(self):
    today = dt.date.today().strftime("%Y-%m-%d")
    try:
        if not db.get_diary(today):
            db.upsert_diary(today, title=None,
                            file_path=f"diary/{today}.md", body="")
        self._on_diary_select(today)
    except Exception as e:
        import traceback; traceback.print_exc()
        messagebox.showerror("新建日记失败", f"{type(e).__name__}: {e}")


def _on_diary_save(self):
    if not self._current_diary_date:
        messagebox.showwarning("提示", "请先在左侧选择或新建一篇日记。")
        return
    title = self.var_diary_title.get().strip() or None
    body = self.txt_diary.get("0.0", "end-1c")
    try:
        db.upsert_diary(
            self._current_diary_date, title,
            file_path=f"diary/{self._current_diary_date}.md",
            body=body,
        )
        self.refresh_diary_list()
        self.lbl_diary_date.configure(
            text=f"{self._current_diary_date}  ·  已保存 ✓",
            text_color=th.PALETTE["success"],
        )
        self.after(1500, lambda: self.lbl_diary_date.configure(
            text=self._current_diary_date, text_color=th.PALETTE["text"]))
    except Exception as e:
        import traceback; traceback.print_exc()
        messagebox.showerror("保存日记失败", f"{type(e).__name__}: {e}")


def _on_diary_open_folder(self):
    folder = DATA_DIR / "diary"
    folder.mkdir(parents=True, exist_ok=True)
    try:
        if sys.platform == "win32":
            os.startfile(str(folder))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(folder)])
    except Exception as e:
        messagebox.showerror("打开失败", str(e))


# 将所有 mix-in 函数挂到 MainWindow 类上（避免被遗漏）
for _name, _fn in list(globals().items()):
    if _name in (
        "build_todos_tab", "refresh_todos",
        "_on_add_todo", "_on_toggle_todo", "_on_delete_todo", "_on_clear_done_todos",
        "build_break_tab", "refresh_break_items",
        "_on_break_pick_file", "_on_break_use_url", "_on_break_add",
        "_on_break_delete", "_on_break_open",
        "build_diary_tab", "refresh_diary_list",
        "_on_diary_select", "_on_diary_new_today", "_on_diary_save",
        "_on_diary_open_folder",
    ):
        setattr(MainWindow, _name, _fn)
