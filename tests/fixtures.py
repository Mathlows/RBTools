"""Construit une fausse bibliothèque Rekordbox (base non chiffrée + vrais fichiers audio)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from rbtools.core.fileops import ffmpeg_exe

DATA = Path(__file__).parent / "data"


def make_audio(path: Path, seconds: int = 8, codec_args: list[str] | None = None, freq: int = 440,
               fake_from: str | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    src = ["-f", "lavfi", "-i", f"anoisesrc=d={seconds}:c=pink:a=0.3", "-f", "lavfi",
           "-i", f"sine=f={freq}:d={seconds}", "-filter_complex", "amix=inputs=2", "-ar", "44100", "-ac", "2"]
    ff = ffmpeg_exe()
    if fake_from:  # encodage basse qualité puis ré-encodage en 320 => « faux 320 »
        tmp = path.with_suffix(".tmp.mp3")
        subprocess.run([ff, "-y", "-loglevel", "error", *src, "-c:a", "libmp3lame", "-b:a", fake_from, str(tmp)],
                       check=True)
        subprocess.run([ff, "-y", "-loglevel", "error", "-i", str(tmp), "-c:a", "libmp3lame", "-b:a", "320k",
                        str(path)], check=True)
        tmp.unlink()
        return
    subprocess.run([ff, "-y", "-loglevel", "error", *src, *(codec_args or []),
                    "-metadata", "title=" + path.stem, str(path)], check=True)


TRACKS = [
    # (fichier, titre, artiste, bpm, plays, hotcues, playlist, args ffmpeg)
    ("Artist A - Song One.mp3", "Song One", "Artist A", 124.0, 5, 3, "Warmup", ["-b:a", "320k"]),
    ("dl/Artist A - Song One (1).mp3", "Song One", "Artist A", 124.0, 0, 0, None, ["-b:a", "320k"]),
    ("wav/Artist A - Song One.wav", "Song One (Original Mix)", "artist a", 124.0, 0, 0, None, []),
    ("Artist B - Track Two (Extended Mix).flac", "Track Two (Extended Mix)", "Artist B", 128.0, 2, 0, "Peak", []),
    ("Artist B - Track Two (Radio Edit).mp3", "Track Two (Radio Edit)", "Artist B", 128.0, 0, 0, None, ["-b:a", "320k"]),
    ("Low - Quality.mp3", "Quality", "Low", 122.0, 0, 0, None, ["-b:a", "128k"]),
    ("Fake - Three Twenty.mp3", "Three Twenty", "Fake", 126.0, 0, 0, None, "FAKE"),
    ("No Bpm - Track.mp3", "Track", "No Bpm", 0.0, 0, 0, None, ["-b:a", "320k"]),
    ("Missing - Gone.mp3", "Gone", "Missing", 130.0, 1, 0, "Peak", ["-b:a", "320k"]),
    ("untagged_file.mp3", "", "", 140.0, 0, 0, None, ["-b:a", "320k"]),
    ("Double - Time.mp3", "Time", "Double", 64.0, 0, 0, None, ["-b:a", "320k"]),
    ("Artist C feat. Someone - Hello World.mp3", "hello world", "ARTIST C ft. Someone", 120.0, 0, 0, None, ["-b:a", "320k"]),
]


def build_library(root: Path, with_music: bool = True) -> dict:
    """Crée root/db/master.db (+xml) et root/music/... Renvoie les chemins et IDs."""
    from pyrekordbox import MasterDatabase

    dbdir = root / "db"
    music = root / "music"
    dbdir.mkdir(parents=True, exist_ok=True)
    shutil.copy(DATA / "master.db", dbdir / "master.db")
    shutil.copy(DATA / "masterPlaylists6.xml", dbdir / "masterPlaylists6.xml")
    db = MasterDatabase(path=dbdir / "master.db", unlock=False)
    from pyrekordbox.masterdb import models as m

    ids: dict[str, str] = {}
    playlists: dict[str, object] = {}
    for fname, title, artist, bpm, plays, hotcues, pl, args in TRACKS:
        p = music / fname
        if args == "FAKE":
            make_audio(p, fake_from="96k")
        else:
            make_audio(p, codec_args=args)
        kw = {"Title": title, "BPM": int(bpm * 100), "Length": 8, "DJPlayCount": str(plays),
              "BitRate": 320 if fname.endswith(".mp3") and "Low" not in fname else (128 if "Low" in fname else 1411),
              "SampleRate": 44100, "Analysed": 105 if bpm else 0}
        if artist:
            a = db.get_artist(Name=artist).first() or db.add_artist(artist)
            kw["ArtistID"] = a.ID
        c = db.add_content(p, **kw)
        ids[fname] = c.ID
        for i in range(hotcues):
            db.add(m.DjmdCue.create(ID=str(db.generate_unused_id(m.DjmdCue)), ContentID=c.ID, InMsec=i * 1000,
                                    Kind=i + 1, ContentUUID=c.UUID, UUID=f"cue-{c.ID}-{i}"))
        if pl:
            if pl not in playlists:
                playlists[pl] = db.create_playlist(pl)
                db.flush()
            db.add_to_playlist(playlists[pl], c)
    db.create_playlist("Empty one")
    db.commit()
    db.close()
    (music / "Missing - Gone.mp3").unlink()
    # Le fichier « perdu » existe ailleurs (pour le relink) :
    make_audio(music / "moved" / "Missing - Gone.mp3", codec_args=["-b:a", "320k"])
    # Fichier orphelin (jamais importé)
    make_audio(music / "Orphan - Never Imported.mp3", codec_args=["-b:a", "320k"])
    return {"db": dbdir / "master.db", "music": music, "ids": ids}
