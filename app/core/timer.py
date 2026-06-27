"""
timer.py
========
番茄钟计时引擎。

设计要点
--------
1. **不依赖 Tk**：纯逻辑层，可独立单测 / 在悬浮窗里复用。
2. **以 200ms 为 tick**：UI 秒级跳动，但精度足够用于累计。
3. **状态机**：
       IDLE -> FOCUS -> (SHORT_BREAK | LONG_BREAK) -> FOCUS -> ...
       任何状态可被 PAUSE / RESUME / RESET 中断。
4. **回调驱动**：UI 通过订阅 listener 刷新，不在这里直接动 UI。

事件名（EventType）
-------------------
- "tick"          : 每 200ms，(remaining_sec, total_sec)
- "phase_change"  : 阶段切换，(new_phase, planned_sec)
- "state_change"  : 状态切换（IDLE/RUNNING/PAUSED）
- "session_done"  : 一个 phase 自然结束（未放弃）
- "session_abort" : 用户重置 / 主动放弃
- "pomodoro_done" : 一整个番茄完成（focus 自然结束）
"""
from __future__ import annotations

import threading
import time
import tkinter.messagebox as _mb  # noqa: F401  (保留给未来交互)
from dataclasses import dataclass
from enum import Enum
from typing import Callable, List, Optional

from .settings import Settings


# ---------------------------------------------------------------------------
# 枚举 & 数据类
# ---------------------------------------------------------------------------
class Phase(str, Enum):
    FOCUS = "focus"
    SHORT_BREAK = "short_break"
    LONG_BREAK = "long_break"


class State(str, Enum):
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"


@dataclass
class PhasePlan:
    phase: Phase
    duration_sec: int


# ---------------------------------------------------------------------------
# 引擎
# ---------------------------------------------------------------------------
class PomodoroEngine:
    TICK_INTERVAL = 0.2  # 秒

    def __init__(self, settings: Settings):
        self._settings = settings
        self._lock = threading.Lock()

        self._state: State = State.IDLE
        self._phase: Phase = Phase.FOCUS
        self._remaining: float = float(settings.focus_minutes * 60)
        self._planned_sec: int = settings.focus_minutes * 60
        self._phase_started_at: float = 0.0
        self._accumulated: float = 0.0   # 当前 phase 已经专注的秒数（含暂停前）

        self._focus_completed: int = 0   # 累计完成的番茄数

        self._listeners: dict[str, List[Callable]] = {}
        self._thread: Optional[threading.Thread] = None
        self._stop_flag = threading.Event()

    # ---------- 对外 API ----------
    @property
    def state(self) -> State:
        return self._state

    @property
    def phase(self) -> Phase:
        return self._phase

    @property
    def remaining_sec(self) -> int:
        return int(round(self._remaining))

    @property
    def planned_sec(self) -> int:
        return self._planned_sec

    @property
    def focus_completed(self) -> int:
        return self._focus_completed

    def on(self, event: str, cb: Callable) -> None:
        """订阅事件。事件名见模块 docstring。"""
        self._listeners.setdefault(event, []).append(cb)

    def off(self, event: str, cb: Callable) -> None:
        if event in self._listeners and cb in self._listeners[event]:
            self._listeners[event].remove(cb)

    def _emit(self, event: str, *args) -> None:
        for cb in list(self._listeners.get(event, [])):
            try:
                cb(*args)
            except Exception as e:  # noqa: BLE001
                print(f"[engine] listener error for {event}: {e}")

    # ---------- 控制 ----------
    def start(self) -> None:
        """开始/继续。"""
        with self._lock:
            if self._state == State.RUNNING:
                return
            if self._state == State.IDLE:
                # 第一次开始
                self._phase = Phase.FOCUS
                self._planned_sec = self._settings.focus_minutes * 60
                self._remaining = float(self._planned_sec)
                self._accumulated = 0.0
                self._phase_started_at = time.time()
            # PAUSED -> RUNNING
            self._state = State.RUNNING
            self._ensure_thread()

        self._emit("state_change", self._state)
        if self._phase_started_at and self._accumulated == 0:
            self._emit("phase_change", self._phase, self._planned_sec)

    def pause(self) -> None:
        with self._lock:
            if self._state != State.RUNNING:
                return
            self._state = State.PAUSED
        self._emit("state_change", self._state)

    def reset(self, *, abort: bool = True) -> None:
        """
        复位到 IDLE。
        - abort=True 把当前未完成的 phase 视为放弃
        - abort=False 不记录（用于外部清空）
        """
        with self._lock:
            if self._state != State.IDLE and abort:
                self._emit(
                    "session_abort",
                    self._phase,
                    int(self._accumulated),
                    self._planned_sec,
                )
            self._stop_flag.set()
            self._state = State.IDLE
            self._phase = Phase.FOCUS
            self._planned_sec = self._settings.focus_minutes * 60
            self._remaining = float(self._planned_sec)
            self._accumulated = 0.0
            self._focus_completed = 0
        self._emit("state_change", self._state)
        self._emit("phase_change", self._phase, self._planned_sec)
        self._emit("tick", self.remaining_sec, self._planned_sec)

    def skip(self) -> None:
        """手动跳到下一阶段（不计入完成数，但仍触发自然结束的回调）。"""
        self._complete_phase(completed=False, manual=True)

    # ---------- 内部循环 ----------
    def _ensure_thread(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_flag.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        last = time.time()
        while not self._stop_flag.is_set():
            time.sleep(self.TICK_INTERVAL)
            now = time.time()
            dt = now - last
            last = now
            with self._lock:
                if self._state != State.RUNNING:
                    continue
                self._remaining = max(0.0, self._remaining - dt)
                self._accumulated += dt
                if self._remaining <= 0.0:
                    # 自然结束
                    self._complete_phase(completed=True, manual=False)
                    continue
            # 在锁外 emit tick（避免回调里再回调造成死锁）
            self._emit("tick", self.remaining_sec, self._planned_sec)

    def _complete_phase(self, *, completed: bool, manual: bool) -> None:
        """
        结束当前 phase：
        - 记录到数据库（仅 focus）
        - 推进到下一阶段
        """
        with self._lock:
            ended_at = int(time.time())
            duration = int(self._accumulated)
            phase = self._phase
            planned = self._planned_sec

            self._emit("session_done", phase, duration, planned, completed)

            # 决定下一阶段
            if phase == Phase.FOCUS:
                # 记录数据库
                if completed:
                    self._focus_completed += 1
                    self._emit("pomodoro_done", self._focus_completed)
                # 推进入休息
                if (
                    self._focus_completed > 0
                    and self._focus_completed % max(1, self._settings.long_break_interval) == 0
                ):
                    next_phase = Phase.LONG_BREAK
                    next_sec = self._settings.long_break_minutes * 60
                else:
                    next_phase = Phase.SHORT_BREAK
                    next_sec = self._settings.short_break_minutes * 60
            else:
                next_phase = Phase.FOCUS
                next_sec = self._settings.focus_minutes * 60

            # 应用下一阶段
            self._phase = next_phase
            self._planned_sec = next_sec
            self._remaining = float(next_sec)
            self._accumulated = 0.0
            self._phase_started_at = time.time()

            # 决定是否继续运行
            auto_break = (phase == Phase.FOCUS
                          and self._settings.auto_start_break
                          and completed)
            auto_focus = (phase != Phase.FOCUS
                          and self._settings.auto_start_focus
                          and completed)
            if manual:
                # 手动 skip：维持当前 RUNNING
                self._state = State.RUNNING
            elif auto_break or auto_focus:
                self._state = State.RUNNING
            else:
                self._state = State.IDLE

        self._emit("state_change", self._state)
        self._emit("phase_change", self._phase, self._planned_sec)
        self._emit("tick", self.remaining_sec, self._planned_sec)
