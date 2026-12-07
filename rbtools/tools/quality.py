"""Qualité audio : débit trop bas et détection des « faux 320 » / faux lossless.

Principe du détecteur : un MP3 encodé en 128 kbps coupe tout au-dessus de ~16 kHz,
un 192 kbps vers ~19 kHz, un vrai 320 kbps monte à ~20 kHz. Si un fichier « 320 » ou
lossless coupe à 16 kHz, c'est qu'il a été ré-encodé depuis une source de mauvaise qualité.
"""
from __future__ import annotations

import subprocess

import numpy as np

from ..core.fileops import LOSSLESS_EXTS, ffmpeg_exe
from ..core.jobs import Job
from ..core.library import Library

SR = 44100
LOSSY = {".mp3", ".m4a", ".aac", ".mp4", ".ogg"}


def low_bitrate(lib: Library, threshold: int = 320) -> list[dict]:
    out = [t for t in lib.tracks() if t["ext"] in LOSSY and 0 < t["bitrate"] < threshold - 5]
    return sorted(out, key=lambda t: t["bitrate"])


def spectral_cutoff(path: str, length: int = 0, seconds: int = 30) -> float | None:
    """Fréquence (Hz) au-dessus de laquelle il n'y a plus de signal, sur un extrait central."""
    start = max(0, (length or 0) // 2 - seconds // 2)
    cmd = [ffmpeg_exe(), "-v", "error", "-ss", str(start), "-t", str(seconds), "-i", path,
           "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
    try:
        raw = subprocess.run(cmd, capture_output=True, timeout=120, check=True).stdout
    except Exception:
        return None
    x = np.frombuffer(raw, dtype=np.float32)
    n = 4096
    if len(x) < n * 4:
        return None
    frames = len(x) // n
    win = np.hanning(n).astype(np.float32)
    spec = np.zeros(n // 2 + 1)
    blocks = x[: frames * n].reshape(frames, n)
    energy = (blocks ** 2).mean(axis=1)
    blocks = blocks[energy > energy.max() * 1e-4]  # on ignore les silences
    if len(blocks) == 0:
        return None
    spec = (np.abs(np.fft.rfft(blocks * win, axis=1)) ** 2).mean(axis=0)
    db = 10 * np.log10(spec + 1e-20)
    freqs = np.fft.rfftfreq(n, 1 / SR)
    # Lissage sur ~100 Hz
    k = 9
    db = np.convolve(db, np.ones(k) / k, mode="same")
    ref = np.median(db[(freqs > 1000) & (freqs < 10000)])
    above = np.where((db > ref - 50) & (freqs > 2000) & (freqs < 21500))[0]
    if len(above) == 0:
        return None
    return float(freqs[above.max()])


def verdict(t: dict, cutoff: float | None) -> tuple[str, str]:
    if cutoff is None:
        return "?", "Analyse impossible"
    khz = cutoff / 1000
    claimed_hq = t["ext"] in LOSSLESS_EXTS or t["bitrate"] >= 256
    if khz < 16.5:
        level, txt = "bad", f"Coupe à {khz:.1f} kHz : qualité réelle ≈ 128 kbps ou moins"
    elif khz < 19.0:
        level, txt = "warn", f"Coupe à {khz:.1f} kHz : qualité réelle ≈ 192 kbps"
    else:
        return "ok", f"Coupe à {khz:.1f} kHz : OK"
    if not claimed_hq:
        return "ok", txt + " (cohérent avec le débit annoncé)"
    return level, txt + (" — faux lossless" if t["ext"] in LOSSLESS_EXTS else " — faux 320")


def scan(lib: Library, job: Job, ids: list[str] | None = None) -> list[dict]:
    tracks = [t for t in lib.tracks() if t["exists"] and (t["ext"] in LOSSLESS_EXTS or t["bitrate"] >= 256)]
    if ids:
        s = set(ids)
        tracks = [t for t in tracks if t["id"] in s]
    out = []
    job.progress(0, len(tracks), "Analyse du spectre…")
    for i, t in enumerate(tracks):
        cut = spectral_cutoff(t["path"], t["length"])
        level, txt = verdict(t, cut)
        if level != "ok":
            out.append({**t, "cutoff": cut, "level": level, "verdict": txt})
        job.progress(i + 1, None, f"{i + 1}/{len(tracks)} — {t['artist']} - {t['title']}")
    out.sort(key=lambda r: (r["level"] != "bad", r["cutoff"] or 0))
    return out
