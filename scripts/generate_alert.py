"""
scripts/generate_alert.py
=========================
生成 1 个简短提示音（钟声/水滴声）到 assets/sounds/alerts/chime.wav。
若已有真实音频，把同名 .wav 放进去即可覆盖。
"""
from __future__ import annotations

import math
import struct
import sys
import wave
from pathlib import Path


def synth_chime(path: Path, sr: int = 44100) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    duration = 1.2
    n = int(sr * duration)
    samples = []
    for i in range(n):
        t = i / sr
        # 包络：起音 0.02s, 余音指数衰减
        env = math.exp(-2.5 * t)
        # 两个频率叠加，听起来像“叮”
        s = (math.sin(2 * math.pi * 880 * t) * 0.6
             + math.sin(2 * math.pi * 1320 * t) * 0.3
             + math.sin(2 * math.pi * 1760 * t) * 0.1)
        samples.append(int(max(-1, min(1, s * env)) * 32767))

    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"".join(struct.pack("<h", s) for s in samples))


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    out = root / "assets" / "sounds" / "alerts" / "chime.wav"
    print(f"-> 生成提示音到 {out}")
    synth_chime(out)
    print(f"   {out.stat().st_size/1024:.1f} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
