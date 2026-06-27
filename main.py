"""
main.py
=======
番茄钟桌面应用入口。

启动：
    python main.py

打包（项目根目录）：
    python build.py
"""
from __future__ import annotations

import os
import sys
import traceback


def _setup_dpi_awareness() -> None:
    """
    Win10/11 默认 DPI 缩放会导致 customtkinter 模糊。
    在主进程启动时调用 SetProcessDpiAwarenessContext 让整个进程声明
    Per-Monitor V2 DPI 感知。
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        ctypes.windll.shcore.SetProcessDpiAwarenessContext(-4)
    except Exception:
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(2)  # Per-Monitor
        except Exception:
            try:
                import ctypes
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass


def _ensure_audio_assets() -> None:
    """
    首次启动时如果 ambient/ 或 alerts/ 为空，自动生成合成音频。
    不覆盖已有文件。
    """
    from app.core.paths import AMBIENT_DIR, ALERT_DIR, ensure_dirs
    from app.core.sound import synthesize_ambient
    ensure_dirs()
    AMBIENT_DIR.mkdir(parents=True, exist_ok=True)
    ALERT_DIR.mkdir(parents=True, exist_ok=True)

    # 缺哪首补哪首
    need_ambient = [n for n in ("rain.wav", "ocean.wav", "cafe.wav", "fire.wav")
                    if not (AMBIENT_DIR / n).exists()]
    if need_ambient:
        print(f"[boot] 生成白噪音: {need_ambient}")
        synthesize_ambient(AMBIENT_DIR, seconds=8)

    chime = ALERT_DIR / "chime.wav"
    if not chime.exists():
        try:
            from scripts.generate_alert import synth_chime
            synth_chime(chime)
        except Exception as e:
            print(f"[boot] 生成提示音失败: {e}")


def main() -> int:
    _setup_dpi_awareness()
    _ensure_audio_assets()

    # 初始化 DB
    from app.core import database as db
    db.init_db()

    # 启动 Tk
    try:
        import customtkinter  # noqa: F401  确认依赖
        try:
            from app.ui.main_window import MainWindow
        except ModuleNotFoundError:
            print("无法解析导入 'app.ui.main_window'，请检查模块路径或确保 'app' 目录在 PYTHONPATH 中。")
            return 1
    except ImportError as e:
        print(f"缺少依赖: {e}\n请先运行: pip install -r requirements.txt")
        return 1

    app = MainWindow()
    app.mainloop()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        # 防止命令行窗口闪退
        if sys.stdout.isatty():
            input("按回车退出...")
