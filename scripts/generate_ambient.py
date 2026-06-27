"""
scripts/generate_ambient.py
===========================
一键生成内置合成白噪音（4 首）到 assets/sounds/ambient/。

运行：
    python scripts/generate_ambient.py
    # 或指定更长时间（默认 8 秒，循环播放够用）
    python scripts/generate_ambient.py --seconds 30

如果你有更喜欢的真实音频（Freesound、ZapSplat 等 CC0 资源），
直接把 .wav / .ogg 拖到 assets/sounds/ambient/ 并重命名为
    rain.wav / ocean.wav / cafe.wav / fire.wav
即可，程序会自动识别。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="生成合成白噪音")
    parser.add_argument("--seconds", type=int, default=8, help="每首时长秒数")
    parser.add_argument("--sr",      type=int, default=22050, help="采样率 Hz")
    parser.add_argument("--out",     type=str, default="assets/sounds/ambient",
                        help="输出目录")
    args = parser.parse_args()

    # 让脚本可从项目根或 scripts/ 下运行
    root = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(root))

    from app.core.sound import synthesize_ambient  # noqa: E402

    out = Path(args.out)
    if not out.is_absolute():
        out = root / out
    out.mkdir(parents=True, exist_ok=True)

    print(f"-> 生成 {args.seconds}s 白噪音到 {out} (sr={args.sr})")
    synthesize_ambient(out, seconds=args.seconds, sr=args.sr)

    for n in ("rain.wav", "ocean.wav", "cafe.wav", "fire.wav"):
        p = out / n
        size = p.stat().st_size if p.exists() else 0
        print(f"   {n}: {size/1024:.1f} KB")
    print("完成。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
