"""
sound.py
========
白噪音 + 提示音播放。

设计
----
- 优先使用 pygame.mixer（功能强，支持独立 channel、音量调节、循环）；
- 若 pygame 不可用则降级到 winsound（仅提示音，无白噪音）；
- 全部走异步线程，避免阻塞 Tk 主循环。
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Dict, Optional

try:
    import pygame  # type: ignore
    _HAS_PYGAME = True
except Exception:  # noqa: BLE001
    _HAS_PYGAME = False

try:
    import winsound  # type: ignore
    _HAS_WINSOUND = True
except Exception:  # noqa: BLE001
    _HAS_WINSOUND = False

from .paths import ambient_path, alert_path


# ---------------------------------------------------------------------------
# 内置白噪音 ID -> 文件名
# ---------------------------------------------------------------------------
AMBIENT_TRACKS: Dict[str, str] = {
    "rain":   "rain.wav",
    "ocean":  "ocean.wav",
    "cafe":   "cafe.wav",
    "fire":   "fire.wav",
}


# ---------------------------------------------------------------------------
# 播放器
# ---------------------------------------------------------------------------
class SoundPlayer:
    """
    单例式音频播放器。
    - 提示音：play_alert(name)
    - 白噪音：play_ambient(id), stop_ambient(), set_volume(0~1)
    """

    def __init__(self):
        self._initialized = False
        self._ambient_channel: Optional["pygame.mixer.Channel"] = None
        self._current_ambient: Optional[str] = None
        self._lock = threading.Lock()
        self._volume: float = 0.5

    # ---------- 初始化 ----------
    def _ensure_init(self) -> bool:
        if self._initialized:
            return True
        if not _HAS_PYGAME:
            return False
        try:
            pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=2048)
            # 预留 channel 0 给白噪音，channel 1 给提示音
            pygame.mixer.set_num_reserved_channels(2)
            self._ambient_channel = pygame.mixer.Channel(0)
            self._initialized = True
        except Exception as e:  # noqa: BLE001
            print(f"[sound] pygame init failed: {e}")
            self._initialized = False
        return self._initialized

    # ---------- 提示音 ----------
    def play_alert(self, name: str = "chime.wav") -> None:
        """异步播放一次提示音。"""
        def _worker():
            path = alert_path(name)
            if not os.path.exists(path):
                # 兜底：用 winsound.MessageBeep
                if _HAS_WINSOUND:
                    try:
                        winsound.MessageBeep(winsound.MB_ICONASTERISK)
                    except Exception:
                        pass
                return
            if self._ensure_init():
                try:
                    s = pygame.mixer.Sound(path)
                    s.set_volume(self._volume)
                    s.play()
                except Exception as e:
                    print(f"[sound] play_alert failed: {e}")
            elif _HAS_WINSOUND:
                try:
                    winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
                except Exception:
                    pass

        threading.Thread(target=_worker, daemon=True).start()

    # ---------- 白噪音 ----------
    @property
    def available_tracks(self) -> Dict[str, str]:
        """只返回实际存在的音频文件。"""
        out: Dict[str, str] = {}
        for k, v in AMBIENT_TRACKS.items():
            if os.path.exists(ambient_path(v)):
                out[k] = v
        return out

    def is_playing(self) -> bool:
        return self._current_ambient is not None

    def current_track(self) -> Optional[str]:
        return self._current_ambient

    def set_volume(self, vol: float) -> None:
        self._volume = max(0.0, min(1.0, float(vol)))
        if self._initialized and self._ambient_channel:
            try:
                self._ambient_channel.set_volume(self._volume)
            except Exception:
                pass

    def play_ambient(self, track_id: str) -> bool:
        """
        切换/开始播放白噪音。
        同一时刻只能播放一个。
        """
        if not self._ensure_init():
            return False
        fname = AMBIENT_TRACKS.get(track_id)
        if not fname:
            return False
        path = ambient_path(fname)
        if not os.path.exists(path):
            print(f"[sound] ambient not found: {path}")
            return False

        with self._lock:
            try:
                snd = pygame.mixer.Sound(path)
                snd.set_volume(self._volume)
                # -1 表示无限循环
                self._ambient_channel.play(snd, loops=-1)
                self._current_ambient = track_id
                return True
            except Exception as e:
                print(f"[sound] play_ambient failed: {e}")
                return False

    def stop_ambient(self) -> None:
        if not self._initialized or not self._ambient_channel:
            return
        with self._lock:
            try:
                self._ambient_channel.stop()
            except Exception:
                pass
            self._current_ambient = None

    def toggle_ambient(self, track_id: str) -> bool:
        """切换播放；若已在播同一首则停止。"""
        if self._current_ambient == track_id:
            self.stop_ambient()
            return False
        return self.play_ambient(track_id)

    # ---------- 关闭 ----------
    def shutdown(self) -> None:
        try:
            if self._initialized and self._ambient_channel:
                self._ambient_channel.stop()
            if _HAS_PYGAME and self._initialized:
                pygame.mixer.quit()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 内置合成白噪音生成器
# ---------------------------------------------------------------------------
def synthesize_ambient(out_dir: Path, seconds: int = 8, sr: int = 22050) -> None:
    """
    当用户没有下载真实音频时，可以运行此函数生成“够用”的合成白噪音 WAV。

    - rain.wav:  带高频噪声 + 低通，模拟雨声
    - ocean.wav: 低频滚动噪声（包络慢），模拟海浪
    - cafe.wav:  中频噪声 + 随机短脉冲，模拟咖啡馆
    - fire.wav:  中低频噪声 + 噼啪随机尖峰，模拟篝火
    """
    import math
    import random
    import struct
    import wave

    out_dir.mkdir(parents=True, exist_ok=True)

    def write_wav(path: Path, samples) -> None:
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)  # 16-bit
            w.setframerate(sr)
            # 限幅
            frames = b"".join(
                struct.pack("<h", max(-32768, min(32767, int(s * 32767))))
                for s in samples
            )
            w.writeframes(frames)

    n = seconds * sr
    random.seed(42)

    # ----- rain -----
    rain = []
    # 一阶低通
    prev = 0.0
    for _ in range(n):
        white = random.uniform(-1, 1)
        prev = prev * 0.6 + white * 0.4
        rain.append(prev * 0.6)
    write_wav(out_dir / "rain.wav", rain)

    # ----- ocean -----
    ocean = []
    period = sr * 6  # 6 秒一波
    for i in range(n):
        env = 0.5 + 0.5 * math.sin(2 * math.pi * i / period)
        white = random.uniform(-1, 1)
        prev = (prev if 'prev' in dir() else 0.0) * 0.9 + white * 0.1
        ocean.append(prev * env * 0.7)
    write_wav(out_dir / "ocean.wav", ocean)

    # ----- cafe -----
    cafe = []
    for i in range(n):
        white = random.uniform(-1, 1)
        # 随机“交谈”短脉冲
        pulse = 0.0
        if random.random() < 0.0008:
            pulse = random.uniform(0.4, 0.8) * random.choice([-1, 1])
        cafe.append((white * 0.25 + pulse) * 0.6)
    write_wav(out_dir / "cafe.wav", cafe)

    # ----- fire -----
    fire = []
    prev = 0.0
    for i in range(n):
        white = random.uniform(-1, 1)
        prev = prev * 0.7 + white * 0.3
        s = prev * 0.5
        # 噼啪：极少量大幅尖峰
        if random.random() < 0.0005:
            s += random.uniform(-0.9, 0.9)
        fire.append(s * 0.7)
    write_wav(out_dir / "fire.wav", fire)
