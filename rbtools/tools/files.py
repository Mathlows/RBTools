"""Fichiers manquants (le « ! » rouge de Rekordbox) et fichiers orphelins."""
from __future__ import annotations

import os
from collections import defaultdict
from pathlib import Path

from ..core.fileops import AUDIO_EXTS
from ..core.jobs import Job
from ..core.library import Library


def _walk_audio(folders: list[str], job: Job | None = None):
    n = 0
    for root in folders:
        if not root or not os.path.isdir(root):
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            # On ignore les dossiers cachés / système (.Trash, $RECYCLE.BIN, PIONEER...)
            dirnames[:] = [d for d in dirnames if not d.startswith((".", "$")) and d not in ("PIONEER", "PioneerDJ")]
            for f in filenames:
                if os.path.splitext(f)[1].lower() in AUDIO_EXTS and not f.startswith("._"):
                    n += 1
                    if job and n % 200 == 0:
                        job.progress(n, None, f"{n} fichiers parcourus")
                    yield os.path.join(dirpath, f)


# ---------------------------------------------------------------- manquants
def find_missing(lib: Library, search: bool = True, job: Job | None = None) -> list[dict]:
    missing = [t for t in lib.tracks() if not t["exists"]]
    index: dict[str, list[str]] = defaultdict(list)
    if search and missing:
        for p in _walk_audio(lib.settings["music_folders"], job):
            index[os.path.basename(p).lower()].append(p)
    out = []
    for t in missing:
        cands = []
        for p in index.get(t["filename"].lower(), []):
            try:
                size = os.path.getsize(p)
            except OSError:
                continue
            cands.append({"path": p, "size": size, "same_size": bool(t["size"]) and size == t["size"]})
        cands.sort(key=lambda c: not c["same_size"])
        out.append({**t, "candidates": cands})
    return out


def relink(lib: Library, pairs: list[dict]) -> dict:
    """pairs = [{"id": ..., "path": nouveau_chemin}]"""
    done, errors = 0, []
    with lib.writing(f"Fichiers manquants : {len(pairs)} chemins mis à jour") as db:
        for p in pairs:
            if not os.path.exists(p["path"]):
                errors.append(f"Introuvable : {p['path']}")
                continue
            lib.set_content_path(db, p["id"], p["path"])
            done += 1
    return {"relinked": done, "errors": errors}


# ---------------------------------------------------------------- orphelins
def find_orphans(lib: Library, job: Job | None = None) -> list[dict]:
    known = {os.path.normcase(os.path.normpath(t["path"])) for t in lib.tracks() if t["path"]}
    # Inclut aussi les morceaux ignorés (samples) : on relit tous les chemins de la base.
    out = []
    for p in _walk_audio(lib.settings["music_folders"], job):
        if os.path.normcase(os.path.normpath(p)) in known:
            continue
        try:
            st = os.stat(p)
        except OSError:
            continue
        out.append({"path": p, "filename": os.path.basename(p), "size": st.st_size,
                    "folder": os.path.dirname(p), "mtime": int(st.st_mtime)})
    out.sort(key=lambda o: o["path"].lower())
    return out


def read_tags(path: str) -> dict:
    """Titre / artiste / album / genre / année via mutagen (repli : nom du fichier)."""
    from ..core.text import split_filename

    info = {"Title": "", "Artist": "", "Album": "", "Genre": "", "Year": 0, "Length": 0, "BitRate": 0,
            "SampleRate": 0}
    try:
        import mutagen

        f = mutagen.File(path, easy=True)
        if f is not None:
            tags = f.tags or {}
            get = lambda k: (tags.get(k) or [""])[0] if hasattr(tags, "get") else ""  # noqa: E731
            info.update(Title=get("title"), Artist=get("artist"), Album=get("album"), Genre=get("genre"))
            y = str(get("date"))[:4]
            info["Year"] = int(y) if y.isdigit() else 0
            if f.info:
                info["Length"] = int(getattr(f.info, "length", 0) or 0)
                info["BitRate"] = int((getattr(f.info, "bitrate", 0) or 0) / 1000)
                info["SampleRate"] = int(getattr(f.info, "sample_rate", 0) or 0)
    except Exception:
        pass
    if not info["Title"]:
        a, t = split_filename(Path(path).stem)
        info["Title"], info["Artist"] = t, info["Artist"] or a
    elif not info["Artist"] and " - " in info["Title"]:
        info["Artist"], info["Title"] = split_filename(info["Title"])
    return info


def import_files(lib: Library, paths: list[str], playlist: str = "Importés", job: Job | None = None) -> dict:
    """Ajoute des fichiers à la collection (tags lus dans le fichier) + playlist RBTools/Importés.
    Rekordbox les analysera au premier chargement (ou via clic droit > Analyser)."""
    added, errors, ids = 0, [], []
    with lib.writing(f"Import de {len(paths)} fichiers orphelins") as db:
        for i, p in enumerate(paths):
            if job is not None:
                job.progress(i, len(paths), f"{i} / {len(paths)} fichiers importés")
            try:
                tags = read_tags(p)
                kw = {"Title": tags["Title"], "Length": tags["Length"], "BitRate": tags["BitRate"],
                      "SampleRate": tags["SampleRate"]}
                if tags["Year"]:
                    kw["ReleaseYear"] = tags["Year"]
                if tags["Artist"]:
                    kw["ArtistID"] = (db.get_artist(Name=tags["Artist"]).first() or db.add_artist(tags["Artist"])).ID
                if tags["Album"]:
                    kw["AlbumID"] = (db.get_album(Name=tags["Album"]).first() or db.add_album(tags["Album"])).ID
                if tags["Genre"]:
                    kw["GenreID"] = (db.get_genre(Name=tags["Genre"]).first() or db.add_genre(tags["Genre"])).ID
                c = db.add_content(p, **kw)
                ids.append(c.ID)
                added += 1
            except Exception as exc:
                errors.append(f"{os.path.basename(p)} : {exc}")
        if ids:
            lib.create_playlist_with(db, playlist, ids, replace=False)
    return {"added": added, "errors": errors}
