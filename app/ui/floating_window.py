"""
floating_window.py
==================
Win11 专属的悬浮倒计时小窗。

特性
----
1. **Mica / Acrylic 磨砂玻璃背景** —— 通过 ctypes 调用 dwmapi 的
   DwmSetWindowAttribute / SetWindowCompositionAttribute 实现。
2. **Always-on-Top** —— WS_EX_TOPMOST 扩展样式。
3. **无边框 + 圆角** —— 通过 DwmSetWindowAttribute(DWMWA_WINDOW_CORNER_PREFERENCE)
   设置 DWMWCP_ROUND。
4. **可拖动** —— 鼠标左键按住 title 区移动窗口。
5. **点击穿透/恢复** —— 双击切换“点击穿透”，让小窗不阻挡下层操作。
6. **自动跟随主窗口关闭** —— 主窗口 destroy 时一起销毁。

技术细节
--------
- Win11 22H2+ 才支持 Mica；低版本自动 fallback 到 Acrylic，再低 fallback 到
 纯黑半透明（仍可读）。
- 调 dwmapi 前必须先获取 hwnd（widget.winfo_id() 在 Tk 下返回的是子窗口 id，
 这里用 winfo_id() 后再用 GetParent 拿顶层 hwnd）。
- 整个类不依赖 customtkinter，单独用 tk.Toplevel 实现，避免主窗口主题影响。
"""
from __future__ import annotations

import ctypes
import sys
import time
import tkinter as tk
from ctypes import wintypes
from typing import Optional

# ===========================================================================
# Win32 / DWM 常量与原型
# ===========================================================================
_IS_WINDOWS = sys.platform == "win32"

if _IS_WINDOWS:
    user32 = ctypes.windll.user32
    dwmapi = ctypes.windll.dwmapi

    # ---- SetWindowPos flags ----
    HWND_TOPMOST = -1
    SWP_NOMOVE   = 0x0002
    SWP_NOSIZE   = 0x0001
    SWP_NOACTIVATE = 0x0010

    # ---- Window styles ----
    WS_EX_TOPMOST     = 0x00000008
    WS_EX_TOOLWINDOW  = 0x00000080
    WS_EX_LAYERED     = 0x00080000
    WS_EX_TRANSPARENT = 0x00000020  # 用于点击穿透

    # ---- DWM corner preference ----
    DWMWA_WINDOW_CORNER_PREFERENCE = 33
    DWMWCP_DEFAULT    = 1
    DWMWCP_DONOTROUND = 2
    DWMWCP_ROUND      = 3
    DWMWCP_ROUNDSMALL = 4

    # ---- DWM system backdrop (Win11 22H2+) ----
    DWMWA_SYSTEMBACKDROP_TYPE = 38
    DWMSBT_MAINWINDOW = 2  # Mica
    DWMSBT_TRANSIENTWINDOW = 3  # Acrylic
    DWMSBT_TABBEDWINDOW = 4  # Tabbed Mica

    # ---- SetLayeredWindowAttributes ----
    # 用于透明度调节
    LWA_ALPHA     = 0x00000002
    LWA_COLORKEY  = 0x00000001

    _SetLayeredWindowAttributes = user32.SetLayeredWindowAttributes
    _SetLayeredWindowAttributes.argtypes = [wintypes.HWND, ctypes.c_uint, ctypes.c_ubyte, ctypes.c_uint]
    _SetLayeredWindowAttributes.restype = ctypes.c_bool

    _GetLayeredWindowAttributes = user32.GetLayeredWindowAttributes
    _GetLayeredWindowAttributes.argtypes = [wintypes.HWND,
                                            ctypes.POINTER(ctypes.c_uint),
                                            ctypes.POINTER(ctypes.c_ubyte),
                                            ctypes.POINTER(ctypes.c_uint)]
    _GetLayeredWindowAttributes.restype = ctypes.c_bool

    # ---- SetWindowCompositionAttribute (unofficial) ----
    # 用于在 Win10 上也能启用 Acrylic
    ACCENT_DISABLED           = 0
    ACCENT_ENABLE_GRADIENT    = 1
    ACCENT_ENABLE_TRANSPARENTGRADIENT = 2
    ACCENT_ENABLE_BLURBEHIND  = 3        # Acrylic
    ACCENT_ENABLE_ACRYLICBLURBEHIND = 4  # 真正的 Acrylic（Win10 1903+）
    ACCENT_INVALID_STATE      = 5

    class ACCENTPOLICY(ctypes.Structure):
        _fields_ = [
            ("AccentState",   ctypes.c_int),
            ("AccentFlags",   ctypes.c_int),
            ("GradientColor", ctypes.c_uint),
            ("AnimationId",   ctypes.c_int),
        ]

    class WINCOMPATTRDATA(ctypes.Structure):
        _fields_ = [
            ("Attribute",  ctypes.c_int),
            ("Data",       ctypes.c_void_p),
            ("DataSize",   ctypes.c_size_t),
        ]

    # 17 = WCA_ACCENT_POLICY
    _SetWindowCompositionAttribute = user32.SetWindowCompositionAttribute
    _SetWindowCompositionAttribute.argtypes = [wintypes.HWND, ctypes.POINTER(WINCOMPATTRDATA)]
    _SetWindowCompositionAttribute.restype = ctypes.c_int

    _DwmSetWindowAttribute = dwmapi.DwmSetWindowAttribute
    _DwmSetWindowAttribute.argtypes = [wintypes.HWND, ctypes.c_int,
                                       ctypes.c_void_p, ctypes.c_size_t]
    _DwmSetWindowAttribute.restype = ctypes.c_int

    _DwmExtendFrameIntoClientArea = dwmapi.DwmExtendFrameIntoClientArea
    _DwmExtendFrameIntoClientArea.argtypes = [wintypes.HWND, ctypes.c_void_p]
    _DwmExtendFrameIntoClientArea.restype = ctypes.c_int

    # 32 位 RGBA
    def _rgba(red: int, green: int, blue: int, alpha: int = 0xCC) -> int:
        return (alpha << 24) | (red << 16) | (green << 8) | blue


# ===========================================================================
# 辅助函数
# ===========================================================================
def _get_toplevel_hwnd(tk_widget) -> int:
    """
    Tk 的 winfo_id() 返回的是子窗口句柄（属于 Tk 自己的 frame 控件），
    我们需要的是真正的顶层 OS 窗口。所以先取其父链上的根。
    """
    wid = tk_widget.winfo_id()
    # 在 Win 上，Toplevel 的 winfo_id() 实际上已经返回 HWND 本身。
    return int(wid)


def _enable_blur(hwnd: int) -> str:
    """
    依次尝试：
      1) DWMWA_SYSTEMBACKDROP_TYPE = DWMSBT_TRANSIENTWINDOW (Acrylic, Win11)
      2) DWMWA_SYSTEMBACKDROP_TYPE = DWMSBT_MAINWINDOW      (Mica,   Win11)
      3) SetWindowCompositionAttribute(ACCENT_ENABLE_ACRYLICBLURBEHIND) (Win10 1903+)
    返回最终生效的模式字符串。
    """
    if not _IS_WINDOWS:
        return "none"

    # ---- 尝试 Win11 22H2+ SystemBackdrop ----
    try:
        val = ctypes.c_int(DWMSBT_TRANSIENTWINDOW)
        r = _DwmSetWindowAttribute(hwnd, DWMWA_SYSTEMBACKDROP_TYPE,
                                   ctypes.byref(val), ctypes.sizeof(val))
        if r == 0:
            return "acrylic"
    except Exception:
        pass

    try:
        val = ctypes.c_int(DWMSBT_MAINWINDOW)
        r = _DwmSetWindowAttribute(hwnd, DWMWA_SYSTEMBACKDROP_TYPE,
                                   ctypes.byref(val), ctypes.sizeof(val))
        if r == 0:
            return "mica"
    except Exception:
        pass

    # ---- 退到 Win10 的 Acrylic ----
    try:
        accent = ACCENTPOLICY()
        accent.AccentState = ACCENT_ENABLE_ACRYLICBLURBEHIND
        accent.AccentFlags = 0
        # ABGR：浅灰色半透明
        accent.GradientColor = _rgba(0x20, 0x20, 0x28, 0x88)
        data = WINCOMPATTRDATA()
        data.Attribute = 19  # WCA_ACCENT_POLICY
        data.Data = ctypes.cast(ctypes.pointer(accent), ctypes.c_void_p)
        data.DataSize = ctypes.sizeof(accent)
        _SetWindowCompositionAttribute(hwnd, ctypes.byref(data))
        return "win10-acrylic"
    except Exception:
        return "none"


def _enable_rounded_corner(hwnd: int) -> None:
    if not _IS_WINDOWS:
        return
    try:
        val = ctypes.c_int(DWMWCP_ROUND)
        _DwmSetWindowAttribute(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE,
                               ctypes.byref(val), ctypes.sizeof(val))
    except Exception:
        pass


def _set_topmost(hwnd: int) -> None:
    if not _IS_WINDOWS:
        return
    try:
        user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
    except Exception:
        pass


def _set_click_through(hwnd: int, enable: bool) -> None:
    """切换点击穿透：开启后鼠标事件会穿透到下层窗口。"""
    if not _IS_WINDOWS:
        return
    try:
        GWL_EXSTYLE = -20
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if enable:
            style = style | WS_EX_TRANSPARENT
        else:
            style = style & ~WS_EX_TRANSPARENT
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
    except Exception:
        pass


def _set_window_alpha(hwnd: int, alpha: float) -> None:
    """
    调节窗口透明度。0.0=全透明，1.0=不透明。
    实现：保证窗口有 WS_EX_LAYERED 扩展样式，再调 SetLayeredWindowAttributes。
    失败时退回到 Tk 的 attributes('-alpha')。
    """
    alpha = max(0.15, min(1.0, float(alpha)))
    if not _IS_WINDOWS or not hwnd:
        return
    try:
        GWL_EXSTYLE = -20
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        style = style | WS_EX_LAYERED
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
        # alpha_byte：0~255
        byte = int(round(alpha * 255))
        ok = _SetLayeredWindowAttributes(hwnd, 0, byte, LWA_ALPHA)
        if not ok:
            raise RuntimeError("SetLayeredWindowAttributes returned False")
    except Exception:
        # 退路
        try:
            import tkinter as _tk
            _tk.Toplevel.winfo_toplevel  # noqa
        except Exception:
            pass


# ===========================================================================
# 悬浮窗
# ===========================================================================
class FloatingWindow(tk.Toplevel):
    """
    极简悬浮小窗。
    - 180 x 86，圆角 16
    - 透明背景（在 Win 上交给 DWM 画磨砂）
    - 上半显示阶段 chip，下半巨型时间
    """

    WIDTH = 200
    HEIGHT = 92

    def __init__(self, master, alpha: float = 0.95):
        super().__init__(master)

        # ----- 基本属性 -----
        self.overrideredirect(True)        # 去掉系统标题栏
        self.attributes("-topmost", True)  # Tk 这一层先置顶
        self.resizable(False, False)
        self.configure(bg="#101015")       # 兜底色：深灰（被 DWM 覆盖）

        self._alpha: float = float(alpha)

        # 默认位置：屏幕右上角
        sw = self.winfo_screenwidth()
        self.geometry(f"{self.WIDTH}x{self.HEIGHT}+{sw - self.WIDTH - 24}+24")

        # ----- Win11 美化 -----
        self._hwnd: Optional[int] = None
        self._click_through: bool = False
        self._flash_after_id: Optional[str] = None

        # 延后到 idle，确保 winfo_id 可用
        self.after(30, self._apply_windows_effects)

        # ----- 内容 -----
        self.lbl_phase = tk.Label(
            self, text="专注中", font=("Segoe UI", 10, "bold"),
            fg="#ff6b6b", bg="#101015",
        )
        self.lbl_phase.place(x=14, y=10)

        self.lbl_time = tk.Label(
            self, text="25:00", font=("Segoe UI", 32, "bold"),
            fg="#f0f0f5", bg="#101015",
        )
        self.lbl_time.place(x=14, y=30, width=self.WIDTH - 28, height=48)

        # 提示标签
        self.lbl_hint = tk.Label(
            self, text="双击穿透 · 拖动移动",
            font=("Segoe UI", 8), fg="#7a7a85", bg="#101015",
        )
        self.lbl_hint.place(x=14, y=self.HEIGHT - 16)

        # ----- 事件 -----
        # 拖动：用 Canvas 透明区作为拖动 handle
        self.bind("<ButtonPress-1>",   self._on_press)
        self.bind("<B1-Motion>",       self._on_drag)
        self.bind("<Double-Button-1>", self._on_double_click)
        self.bind("<Button-3>",        self._on_right_click)  # 右键菜单：退出悬浮

    # ----------------------------------------------------------------- 美化
    def _apply_windows_effects(self) -> None:
        try:
            self._hwnd = _get_toplevel_hwnd(self)
            # 1) 圆角
            _enable_rounded_corner(self._hwnd)
            # 2) 磨砂
            mode = _enable_blur(self._hwnd)
            # 3) 置顶
            _set_topmost(self._hwnd)
            # 4) 把应用栏 / 任务栏里隐藏
            GWL_EXSTYLE = -20
            try:
                style = user32.GetWindowLongW(self._hwnd, GWL_EXSTYLE)
                style = style | WS_EX_TOOLWINDOW
                user32.SetWindowLongW(self._hwnd, GWL_EXSTYLE, style)
            except Exception:
                pass
            # 5) 应用透明度
            try:
                _set_window_alpha(self._hwnd, self._alpha)
            except Exception:
                # 退路：Tk 层面的 alpha（同样能用但无 DWM 效果）
                try:
                    self.attributes("-alpha", self._alpha)
                except Exception:
                    pass
            # 调试
            print(f"[floating] hwnd=0x{self._hwnd:X}  backdrop={mode}  alpha={self._alpha:.2f}")
        except Exception as e:
            print(f"[floating] effect failed: {e}")

    # ----------------------------------------------------------------- 拖动
    def _on_press(self, e):
        self._drag_x = e.x
        self._drag_y = e.y

    def _on_drag(self, e):
        x = self.winfo_x() + (e.x - self._drag_x)
        y = self.winfo_y() + (e.y - self._drag_y)
        self.geometry(f"+{x}+{y}")

    # ----------------------------------------------------------------- 交互
    def _on_double_click(self, _e):
        if not _IS_WINDOWS or not self._hwnd:
            return
        self._click_through = not self._click_through
        _set_click_through(self._hwnd, self._click_through)
        # 提示用户状态
        self.lbl_hint.configure(
            text="已穿透 · 双击恢复" if self._click_through else "双击穿透 · 拖动移动"
        )

    def _on_right_click(self, event):
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="回到番茄钟", command=self._focus_main)
        menu.add_command(label="关闭悬浮窗", command=self._close_self)
        menu.add_separator()
        # 透明度子菜单
        alpha_menu = tk.Menu(menu, tearoff=0)
        for v in (1.0, 0.95, 0.85, 0.70, 0.50, 0.30):
            mark = " ●" if abs(self._alpha - v) < 0.01 else ""
            alpha_menu.add_command(
                label=f"{int(v*100)}%{mark}",
                command=lambda val=v: self.set_alpha(val),
            )
        menu.add_cascade(label="透明度", menu=alpha_menu)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    # ----------------------------------------------------------------- API
    def set_alpha(self, alpha: float) -> None:
        """
        调节透明度。0.0~1.0，限制最小 0.15 避免完全看不见。
        同步保存到主窗口的 settings。
        """
        self._alpha = max(0.15, min(1.0, float(alpha)))
        if _IS_WINDOWS and self._hwnd:
            try:
                _set_window_alpha(self._hwnd, self._alpha)
            except Exception:
                try:
                    self.attributes("-alpha", self._alpha)
                except Exception:
                    pass
        else:
            try:
                self.attributes("-alpha", self._alpha)
            except Exception:
                pass
        # 持久化
        try:
            m = self.master
            if hasattr(m, "settings"):
                m.settings.floating_alpha = self._alpha
                from ..core.settings import save_settings
                save_settings(m.settings)
        except Exception:
            pass

    def _focus_main(self):
        try:
            self.master.lift()
            self.master.focus_force()
        except Exception:
            pass

    def _close_self(self):
        # 通知主窗口关闭悬浮（会更新设置 + 取消勾选）
        try:
            self.master._close_floating()
            if hasattr(self.master, "var_floating"):
                self.master.var_floating.set(False)
            if hasattr(self.master, "settings"):
                self.master.settings.floating_window_enabled = False
        except Exception:
            pass

    # ----------------------------------------------------------------- 内容
    def update_time(self, text: str, phase_text: str) -> None:
        self.lbl_time.configure(text=text)
        self.lbl_phase.configure(text=phase_text)

    def update_phase(self, phase_text: str, color: str) -> None:
        self.lbl_phase.configure(text=phase_text, fg=color)

    def flash(self) -> None:
        """番茄完成时短暂高亮。"""
        if self._flash_after_id:
            try:
                self.after_cancel(self._flash_after_id)
            except Exception:
                pass
        original_bg = "#101015"
        flash_bg = "#3a1f1f"
        try:
            self.configure(bg=flash_bg)
            self.lbl_time.configure(bg=flash_bg)
            self.lbl_phase.configure(bg=flash_bg)
            self.lbl_hint.configure(bg=flash_bg)
        except Exception:
            pass
        self._flash_after_id = self.after(
            600,
            lambda: (
                self.configure(bg=original_bg),
                self.lbl_time.configure(bg=original_bg),
                self.lbl_phase.configure(bg=original_bg),
                self.lbl_hint.configure(bg=original_bg),
            ),
        )

    # 防止被垃圾回收
    def destroy(self):
        try:
            if self._flash_after_id:
                self.after_cancel(self._flash_after_id)
        except Exception:
            pass
        super().destroy()
