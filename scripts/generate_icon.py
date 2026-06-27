"""
scripts/generate_icon.py
========================
生成 assets/icon.ico —— 一颗圆胖番茄。
首次打包前可运行：python scripts/generate_icon.py
"""
from __future__ import annotations

import math
import struct
import sys
import zlib
from pathlib import Path


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


def _make_png(size: int) -> bytes:
    """画一个圆胖番茄，返回 PNG 字节。"""
    w = h = size
    img = bytearray()
    cx, cy = size / 2, size / 2 + size * 0.05
    r  = size * 0.42
    # 番茄身体
    body_color = (0xE2, 0x4B, 0x4B)
    # 高光
    hl_color   = (0xFF, 0x6B, 0x6B)
    # 叶子
    leaf_color = (0x4A, 0xC2, 0x6E)
    # 茎
    stem_color = (0x3B, 0x8B, 0x4E)
    # 背景透明

    for y in range(h):
        img.append(0)  # filter byte
        for x in range(w):
            dx, dy = x - cx, y - cy
            d = math.hypot(dx, dy)

            if d < r:
                # 番茄身体
                # 左侧高光
                hl_d = math.hypot(x - (cx - r * 0.35), y - (cy - r * 0.35))
                if hl_d < r * 0.35:
                    img += bytes(hl_color)
                else:
                    # 底部稍深
                    shade = max(0.7, 1 - max(0, dy) / (r * 2))
                    c = tuple(int(v * shade) for v in body_color)
                    img += bytes(c)
                img[-3] = 255  # alpha placeholder
                a = 255
            elif abs(dy + size * 0.1) < size * 0.08 and abs(dx) < size * 0.30:
                # 茎
                img += bytes(stem_color)
                a = 255
            elif d < r * 1.15 and dy < -r * 0.6 and abs(dx) < size * 0.32:
                # 顶部三叶
                leaf_y = y - (cy - r * 0.85)
                if abs(leaf_y - math.sin((x - cx) / 6) * 4) < size * 0.06:
                    img += bytes(leaf_color)
                else:
                    a = 0
                    img += bytes((0, 0, 0, 0))
            else:
                img += bytes((0, 0, 0, 0))
                a = 0

    # 上面 alpha 处理是简化的，这里把 alpha 写满
    # 重构：使用 RGBA 写一遍
    out = bytearray()
    for y in range(h):
        out.append(0)
        for x in range(w):
            dx, dy = x - cx, y - cy
            d = math.hypot(dx, dy)

            if d < r:
                hl_d = math.hypot(x - (cx - r * 0.35), y - (cy - r * 0.35))
                if hl_d < r * 0.35:
                    r_, g_, b_ = hl_color
                else:
                    shade = max(0.7, 1 - max(0, dy) / (r * 2))
                    r_, g_, b_ = (int(v * shade) for v in body_color)
                a = 255
            elif abs(dy + size * 0.1) < size * 0.08 and abs(dx) < size * 0.30:
                r_, g_, b_ = stem_color
                a = 255
            elif d < r * 1.15 and dy < -r * 0.6 and abs(dx) < size * 0.32:
                leaf_y = y - (cy - r * 0.85)
                if abs(leaf_y - math.sin((x - cx) / 6) * 4) < size * 0.06:
                    r_, g_, b_ = leaf_color
                    a = 255
                else:
                    r_, g_, b_, a = 0, 0, 0, 0
            else:
                r_, g_, b_, a = 0, 0, 0, 0
            out += bytes((r_, g_, b_, a))

    raw = bytes(out)
    sig  = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)  # RGBA, 8-bit
    idat = zlib.compress(raw, 9)
    return (sig
            + _png_chunk(b"IHDR", ihdr)
            + _png_chunk(b"IDAT", idat)
            + _png_chunk(b"IEND", b""))


def _make_ico(sizes, png_bytes_list) -> bytes:
    """把多张 PNG 打包成 ICO。"""
    n = len(sizes)
    out = bytearray()
    out += struct.pack("<HHH", 0, 1, n)
    offset = 6 + n * 16
    for sz, png in zip(sizes, png_bytes_list):
        # ICONDIRENTRY
        w_b = sz if sz < 256 else 0
        h_b = sz if sz < 256 else 0
        out += struct.pack("<BBBBHHII", w_b, h_b, 0, 0, 1, 32, len(png), offset)
        offset += len(png)
    for png in png_bytes_list:
        out += png
    return bytes(out)


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    out = root / "assets" / "icon.ico"
    out.parent.mkdir(parents=True, exist_ok=True)

    sizes = [16, 32, 48, 64, 128, 256]
    pngs = [_make_png(s) for s in sizes]
    ico = _make_ico(sizes, pngs)
    out.write_bytes(ico)
    print(f"-> 生成 {out}  ({out.stat().st_size/1024:.1f} KB, sizes={sizes})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
