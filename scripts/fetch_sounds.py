"""
scripts/fetch_sounds.py
=======================
从 Freesound（CC0 资源）抓白噪音。**可选**。

由于 Freesound 需要 API key，这里只提供一个**手动下载清单**生成器：
输出 assets/sounds/ambient/README.md，里面列出每首的下载链接。

使用：
    python scripts/fetch_sounds.py
    # 打开生成的 README 里的链接，手动下载 .wav，放到对应目录
"""
from __future__ import annotations

import sys
from pathlib import Path


SOURCES = {
    "rain": [
        ("Freesound", "https://freesound.org/search/?q=rain+ambient"),
        ("Pixabay",   "https://pixabay.com/sound-effects/search/rain/"),
        ("Mixkit",    "https://mixkit.co/free-sound-effects/rain/"),
    ],
    "ocean": [
        ("Freesound", "https://freesound.org/search/?q=ocean+waves"),
        ("Pixabay",   "https://pixabay.com/sound-effects/search/ocean%20waves/"),
    ],
    "cafe": [
        ("Freesound", "https://freesound.org/search/?q=cafe+ambience"),
        ("Pixabay",   "https://pixabay.com/sound-effects/search/cafe%20ambience/"),
    ],
    "fire": [
        ("Freesound", "https://freesound.org/search/?q=fireplace+crackling"),
        ("Pixabay",   "https://pixabay.com/sound-effects/search/fire%20crackle/"),
    ],
}

LABELS = {
    "rain":  "雨声",
    "ocean": "海浪",
    "cafe":  "咖啡馆",
    "fire":  "篝火",
}


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    out_dir = root / "assets" / "sounds" / "ambient"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_md = out_dir / "README.md"

    lines = [
        "# 白噪音下载清单",
        "",
        "把你下载的 .wav / .ogg 文件**重命名**为下面的文件名后，",
        f"放到本目录 (`{out_dir.relative_to(root)}`) 即可。",
        "",
    ]
    for tid, sources in SOURCES.items():
        lines.append(f"## {LABELS[tid]} (`{tid}.wav`)")
        lines.append("")
        for name, url in sources:
            lines.append(f"- **{name}**: <{url}>")
        lines.append("")

    out_md.write_text("\n".join(lines), encoding="utf-8")
    print(f"已生成 {out_md}")
    print("打开它，按提示下载并放入文件即可。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
