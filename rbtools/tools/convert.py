"""Conversion WAV / FLAC / AIFF -> MP3 320 kbps adapté à Rekordbox.

- MP3 CBR 320 kbps (LAME), 44,1 ou 48 kHz, tags ID3v2.3 (le format le mieux lu par
  Rekordbox et les CDJ), pochette conservée.
- Le morceau garde son entrée dans Rekordbox : seul le chemin change, donc cues,
  playlists, historique, analyse et My Tags sont conservés.
- Le fichier d'origine part à la corbeille (réglable).
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from ..core.fileops import LOSSLESS_EXTS, ffmpeg_exe, unique_path
from ..core.jobs import Job
from ..core.library import Library


def candidates(lib: Library) -> list[dict]:
    out = [t for t in lib.tracks() if t["exists"] and (t["ext"] in LOSSLESS_EXTS or t["filetype"] == "ALAC")]
    for t in out:
        t["estimated_mp3"] = int(max(t["length"], 1) * 320_000 / 8)
    return sorted(out, key=lambda t: -t["size"])


def _cmd(src: str, dst: str, t: dict, with_cover: bool) -> list[str]:
    sr = t["samplerate"] if t["samplerate"] in (44100, 48000) else 44100
    cmd = [ffmpeg_exe(), "-y", "-v", "error", "-i", src, "-map", "0:a:0"]
    if with_cover:
        cmd += ["-map", "0:v:0?", "-c:v", "copy", "-disposition:v", "attached_pic"]
    cmd += ["-c:a", "libmp3lame", "-b:a", "320k", "-ar", str(sr), "-ac", "2",
            "-map_metadata", "0", "-id3v2_version", "3", "-write_id3v1", "1"]
    for key, val in (("title", t["title"]), ("artist", t["artist"]), ("album", t["album"]),
                     ("genre", t["genre"]), ("date", t["year"] or ""), ("comment", t["comment"])):
        if val:
            cmd += ["-metadata", f"{key}={val}"]
    return cmd + [dst]


def convert_file(t: dict) -> str:
    src = t["path"]
    dst = unique_path(Path(src).with_suffix(".mp3"))
    tmp = dst.with_name(dst.stem + ".rbtools-tmp.mp3")
    try:
        r = subprocess.run(_cmd(src, str(tmp), t, True), capture_output=True, text=True)
        if r.returncode != 0:  # pochette dans un format non supporté : on réessaie sans
            r = subprocess.run(_cmd(src, str(tmp), t, False), capture_output=True, text=True)
        if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size == 0:
            raise RuntimeError(r.stderr.strip()[-300:] or "échec ffmpeg")
        os.replace(tmp, dst)
    finally:
        if tmp.exists():
            tmp.unlink()
    return str(dst)


def convert(lib: Library, ids: list[str], job: Job, trash_original: bool | None = None) -> dict:
    if trash_original is None:
        trash_original = bool(lib.settings["convert_trash_original"])
    tracks = [lib.track(i) for i in ids]
    tracks = [t for t in tracks if t and t["exists"]]
    done: list[tuple[dict, str]] = []
    errors = []
    job.progress(0, len(tracks), "Conversion…")
    for i, t in enumerate(tracks):
        try:
            done.append((t, convert_file(t)))
        except Exception as exc:
            errors.append(f"{t['filename']} : {exc}")
        job.progress(i + 1, None, f"{i + 1}/{len(tracks)} — {t['filename']}")
    if not done:
        return {"converted": 0, "errors": errors, "freed": 0}

    job.message = "Mise à jour de la base Rekordbox…"
    try:
        with lib.writing(f"Conversion MP3 de {len(done)} fichiers") as db:
            for t, new in done:
                c = db.get_content(ID=t["id"])
                lib.set_content_path(db, t["id"], new)
                c.FileType = 1  # MP3
                c.BitRate = 320
                c.BitDepth = 16
                c.FileSize = os.path.getsize(new)
                c.SampleRate = t["samplerate"] if t["samplerate"] in (44100, 48000) else 44100
    except Exception:
        for _, new in done:  # la base n'a pas bougé : on retire les MP3 créés
            try:
                os.remove(new)
            except OSError:
                pass
        raise
    freed = 0
    if trash_original:
        used = lib.used_paths()
        old = [t["path"] for t, _ in done if os.path.normcase(os.path.normpath(t["path"])) not in used]
        res = lib.trash_files(old)
        errors += res["errors"]
        freed = res["freed"] - sum(os.path.getsize(n) for _, n in done)
    return {"converted": len(done), "errors": errors, "freed": max(freed, 0)}
