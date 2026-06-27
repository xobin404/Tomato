"""
build.py
========
一键打包脚本 —— PyInstaller --onedir。

用法（在项目根目录）：
    python build.py            # 打包到 dist/TomatoClock/
    python build.py --clean    # 先清理 dist/ build/ 再打包
    python build.py --onefile  # 改用 --onefile 模式（启动更慢但分发简单）

打包前的依赖：
    pip install -r requirements.txt
    pip install pyinstaller

输出目录：
    dist/TomatoClock/TomatoClock.exe   (双击直接运行)
    dist/TomatoClock/_internal/...     (依赖与资源)
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


PROJECT_NAME = "TomatoClock"
ICON_PATH    = "assets/icon.ico"  # 不存在也不影响，只是没有自定义图标
ENTRY        = "main.py"


def main() -> int:
    parser = argparse.ArgumentParser(description="打包番茄钟")
    parser.add_argument("--clean",    action="store_true", help="先清理 dist/ build/")
    parser.add_argument("--onefile",  action="store_true", help="改用 --onefile")
    parser.add_argument("--noconsole", action="store_true", default=True,
                        help="不显示控制台（默认开启）")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent
    dist = root / "dist" / PROJECT_NAME
    build = root / "build"

    if args.clean and (root / "dist").exists():
        print(f"[clean] 删除 {root/'dist'}")
        shutil.rmtree(root / "dist", ignore_errors=True)
    if args.clean and build.exists():
        print(f"[clean] 删除 {build}")
        shutil.rmtree(build, ignore_errors=True)

    # 资源参数：把整个 assets/ 打进 _MEIPASS
    sep = ";" if sys.platform == "win32" else ":"
    add_data = [
        f"assets{sep}assets",
    ]

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--name", PROJECT_NAME,
        "--windowed" if args.noconsole else "--console",
        "--onedir" if not args.onefile else "--onefile",
    ]
    for d in add_data:
        cmd += ["--add-data", d]
    if (root / ICON_PATH).exists():
        cmd += ["--icon", str(root / ICON_PATH)]
    cmd.append(ENTRY)

    print(">>", " ".join(f'"{c}"' if " " in c else c for c in cmd))
    rc = subprocess.call(cmd, cwd=root)
    if rc != 0:
        print(f"\n[FAIL] PyInstaller 返回 {rc}")
        return rc

    # 后处理：把 assets 复制到输出目录（--onedir 默认已带；保险起见再拷一次）
    if not args.onefile:
        src_assets = root / "assets"
        dst_assets = dist / "assets"
        if src_assets.exists():
            if dst_assets.exists():
                shutil.rmtree(dst_assets)
            print(f"[copy] {src_assets} -> {dst_assets}")
            shutil.copytree(src_assets, dst_assets)
        exe = dist / f"{PROJECT_NAME}.exe"
        print(f"\n[OK] 打包完成: {exe}")
        print("     把 dist/TomatoClock/ 整个目录拷给用户即可。")
    else:
        exe = root / "dist" / f"{PROJECT_NAME}.exe"
        print(f"\n[OK] 打包完成: {exe}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
