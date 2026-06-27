"""
paths.py
========
统一管理项目中所有“资源/数据”目录的绝对路径。
- 开发模式：基于本文件位置向上回溯到项目根目录
- 打包模式（PyInstaller --onedir）：基于 sys._MEIPASS / 可执行文件父目录

所有需要访问 assets/、data/、settings.json 的模块都应使用本模块的函数，
不要在代码里硬编码相对路径。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _detect_base_dir() -> Path:
    """
    返回项目“可写”根目录：
    - 冻结（PyInstaller --onedir）下，使用可执行文件所在目录；
    - 普通 Python 运行时，使用本文件向上两级（tomato_clock/）。
    """
    if getattr(sys, "frozen", False):
        # PyInstaller 冻结：可执行文件所在目录
        return Path(sys.executable).resolve().parent
    # 普通开发模式：.../tomato_clock/app/core/paths.py -> .../tomato_clock/
    return Path(__file__).resolve().parent.parent.parent


def _detect_asset_dir() -> Path:
    """
    返回“只读资源”根目录（assets/）。
    - 冻结模式下，PyInstaller 会把数据资源解压到 sys._MEIPASS；
    - 普通模式下，直接使用项目内的 assets/。
    """
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "assets"
    return _detect_base_dir() / "assets"


# 全局单例
BASE_DIR: Path = _detect_base_dir()
ASSET_DIR: Path = _detect_asset_dir()
DATA_DIR: Path = BASE_DIR / "data"

# 子目录
SOUND_DIR: Path = ASSET_DIR / "sounds"
AMBIENT_DIR: Path = SOUND_DIR / "ambient"
ALERT_DIR: Path = SOUND_DIR / "alerts"

# 数据文件
SETTINGS_PATH: Path = DATA_DIR / "settings.json"
DB_PATH: Path = DATA_DIR / "tomato.db"


def ensure_dirs() -> None:
    """确保 data/ 等可写目录存在。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def asset_path(*parts: str) -> str:
    """拼装资源绝对路径（用于 pygame.mixer.load 等）。"""
    return str(ASSET_DIR.joinpath(*parts))


def ambient_path(name: str) -> str:
    """拼装白噪音音频绝对路径，例如 ambient_path('rain.wav')。"""
    return str(AMBIENT_DIR / name)


def alert_path(name: str) -> str:
    """拼装提示音绝对路径，例如 alert_path('chime.wav')。"""
    return str(ALERT_DIR / name)
