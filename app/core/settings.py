"""
settings.py
===========
用户配置的读写（JSON），包括：
- 专注 / 短休 / 长休 时长
- 长休间隔（每完成 N 个番茄进入一次长休）
- 白噪音默认音量、默认曲目
- 外部音乐软件路径
- 悬浮窗开关

使用 JSON 而非 SQLite：配置项是少量键值对，JSON 可读性更好。
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict

from .paths import SETTINGS_PATH, ensure_dirs


# ---------------------------------------------------------------------------
# 数据类（默认值）
# ---------------------------------------------------------------------------
@dataclass
class Settings:
    focus_minutes: int = 25            # 单个番茄专注时长（分钟）
    short_break_minutes: int = 5       # 短休时长
    long_break_minutes: int = 15       # 长休时长
    long_break_interval: int = 4       # 每完成 N 个番茄进入一次长休

    auto_start_break: bool = True      # 专注结束是否自动开始休息
    auto_start_focus: bool = False     # 休息结束是否自动开始下一轮专注

    ambient_default: str = "rain"      # 默认白噪音
    ambient_volume: float = 0.5        # 0.0 ~ 1.0
    alert_volume: float = 0.7

    music_app_path: str = ""           # 外部音乐软件绝对路径（用户配置）
    floating_window_enabled: bool = False
    floating_alpha: float = 0.95        # 悬浮窗透明度 0.15~1.0

    # 未来扩展字段不会被覆盖
    extra: Dict[str, Any] = field(default_factory=dict)


DEFAULT = Settings()


# ---------------------------------------------------------------------------
# 读写
# ---------------------------------------------------------------------------
def _merge(defaults: Settings, raw: Dict[str, Any]) -> Settings:
    """
    把 raw 中的键合并到 defaults。未知键塞进 extra，已知键做类型转换。
    这样后续版本新增字段时老配置也能用。
    """
    known = {k for k in defaults.__dataclass_fields__ if k != "extra"}
    merged: Dict[str, Any] = asdict(defaults)
    for k, v in raw.items():
        if k == "extra" and isinstance(v, dict):
            merged["extra"].update(v)
        elif k in known:
            merged[k] = v
        else:
            merged["extra"][k] = v
    return Settings(**merged)


def load_settings(path: Path = SETTINGS_PATH) -> Settings:
    """从 JSON 读取；不存在或损坏时返回默认配置。"""
    ensure_dirs()
    if not path.exists():
        return DEFAULT
    try:
        with path.open("r", encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            return DEFAULT
        return _merge(DEFAULT, raw)
    except (json.JSONDecodeError, OSError):
        # 配置文件损坏时备份并返回默认
        try:
            path.rename(path.with_suffix(".json.bak"))
        except OSError:
            pass
        return DEFAULT


def save_settings(settings: Settings, path: Path = SETTINGS_PATH) -> None:
    """写入 JSON，使用 indent=2 方便用户手编辑。"""
    ensure_dirs()
    payload = asdict(settings)
    # 把 extra 合并到顶层，保持可读
    extra = payload.pop("extra", {}) or {}
    payload.update(extra)
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
