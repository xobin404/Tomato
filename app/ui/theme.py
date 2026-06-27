"""
theme.py
========
集中管理 customtkinter 的颜色 / 字体，使整个 UI 视觉一致。
Win11 风格：圆角 + 适度留白 + 半透明感。
"""
from __future__ import annotations

# ---------- 调色板（深色） ----------
PALETTE = {
    "bg":            "#1c1c1f",
    "bg_elevated":   "#26262b",
    "bg_card":       "#2b2b32",
    "border":        "#3a3a42",
    "text":          "#f0f0f5",
    "text_dim":      "#a0a0aa",
    "accent":        "#ff6b6b",     # 番茄红
    "accent_dim":    "#7a3a3a",
    "success":       "#4ade80",     # 休息绿
    "warning":       "#fbbf24",
    "danger":        "#ef4444",
    "info":          "#60a5fa",
}

FONT_FAMILY = "Segoe UI"


def font(size: int = 14, weight: str = "normal") -> tuple:
    return (FONT_FAMILY, size, weight)


# ---------- 字体预设 ----------
F_TITLE    = font(28, "bold")
F_BIG      = font(72, "bold")     # 倒计时大数字
F_BIG_PHASE= font(16, "bold")
F_HEADING  = font(18, "bold")
F_BODY     = font(13)
F_SMALL    = font(11)
F_BUTTON   = font(13, "bold")
