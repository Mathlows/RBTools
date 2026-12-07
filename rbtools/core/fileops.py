"""Opérations sur les fichiers : corbeille, noms valides, extensions audio, ffmpeg."""
from __future__ import annotations

import os
import re
import shutil
import unicodedata
from pathlib import Path

AUDIO_EXTS = {".mp3", ".wav", ".aif", ".aiff", ".flac", ".m4a", ".mp4", ".aac", ".alac", ".ogg"}
LOSSLESS_EXTS = {".wav", ".aif", ".aiff", ".flac", ".alac"}


def to_trash(path: str | Path) -> bool:
    """Envoie un fichier à la corbeille (Windows / macOS / Linux). Renvoie False s'il n'existe pas."""
    from send2trash import send2trash

    p = Path(path)
    if not p.exists():
        return False
    send2trash(str(p))
    return True


_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_filename(name: str, max_len: int = 180) -> str:
    """Nom de fichier valide sur Windows ET macOS."""
    name = unicodedata.normalize("NFC", name)
    name = _INVALID.sub("_", name).strip().rstrip(".")
    name = re.sub(r"\s+", " ", name)
    reserved = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
    if name.upper() in reserved or not name:
        name = f"_{name}"
    return name[:max_len]


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    i = 2
    while True:
        cand = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not cand.exists():
            return cand
        i += 1


def same_file(a: str | Path, b: str | Path) -> bool:
    return os.path.normcase(os.path.normpath(str(a))) == os.path.normcase(os.path.normpath(str(b)))


def ffmpeg_exe() -> str:
    """ffmpeg du système si présent, sinon celui embarqué par imageio-ffmpeg."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:  # pragma: no cover
        raise RuntimeError(
            "ffmpeg introuvable. Installe-le (https://ffmpeg.org) ou `pip install imageio-ffmpeg`."
        ) from exc


def human_size(n: float) -> str:
    for unit in ("o", "Ko", "Mo", "Go", "To"):
        if abs(n) < 1024 or unit == "To":
            return f"{n:.0f} {unit}" if unit == "o" else f"{n:.1f} {unit}"
        n /= 1024
    return str(n)
