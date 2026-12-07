"""Playlists « hygiène » générées automatiquement + nettoyage des playlists."""
from __future__ import annotations

import datetime as dt
from collections import Counter

from ..core.fileops import LOSSLESS_EXTS
from ..core.library import Library


def _days_ago(date_str: str) -> int | None:
    try:
        return (dt.date.today() - dt.date.fromisoformat(date_str[:10])).days
    except (ValueError, TypeError):
        return None


def _never(t: dict) -> bool:
    return t["plays"] == 0 and not t["last_played"]


def _not_played_1y(t: dict) -> bool:
    if t["last_played"]:
        d = _days_ago(t["last_played"])
        return d is not None and d > 365
    d = _days_ago(t["added"])
    return d is not None and d > 365


RULES = {
    "never_played": ("Jamais joués", _never),
    "not_played_1y": ("Pas joués depuis 1 an", _not_played_1y),
    "added_30d": ("Ajoutés ces 30 jours", lambda t: (_days_ago(t["added"]) or 9999) <= 30),
    "no_cues": ("Sans cue", lambda t: t["hotcues"] + t["memcues"] == 0),
    "no_playlist": ("Dans aucune playlist", lambda t: not t["playlists"]),
    "low_quality": ("Basse qualité (< 320)", lambda t: t["ext"] not in LOSSLESS_EXTS and 0 < t["bitrate"] < 315),
    "lossless": ("WAV / FLAC / AIFF", lambda t: t["ext"] in LOSSLESS_EXTS),
    "to_analyse": ("À analyser", lambda t: not t["analysed"] or not t["bpm"] or not t["key"]),
    "missing": ("Fichiers manquants", lambda t: not t["exists"]),
}


def preview(lib: Library) -> list[dict]:
    tracks = lib.tracks()
    return [{"rule": k, "name": name, "count": sum(1 for t in tracks if fn(t))} for k, (name, fn) in RULES.items()]


def generate(lib: Library, rules: list[str]) -> dict:
    created = {}
    with lib.writing(f"Playlists hygiène : {', '.join(rules)}") as db:
        for r in rules:
            if r not in RULES:
                continue
            name, fn = RULES[r]
            ids = [t["id"] for t in lib.tracks() if fn(t)]
            lib.create_playlist_with(db, name, ids, replace=True)
            created[name] = len(ids)
    return {"created": created}


def save_playlist(lib: Library, name: str, ids: list[str]) -> dict:
    with lib.writing(f"Playlist {name}") as db:
        lib.create_playlist_with(db, name, ids, replace=True)
    return {"name": name, "count": len(ids)}


# ---------------------------------------------------------------- nettoyage
SPECIAL = {"100000"}  # playlists système (Cloud Library Sync...)


def find_problems(lib: Library) -> dict:
    pls = [p for p in lib.playlists() if p["attribute"] >= 0 and p["id"] not in SPECIAL]
    children = Counter(p["parent"] for p in pls)
    empty = [p for p in pls if p["attribute"] == 0 and p["count"] == 0]
    empty_folders = [p for p in pls if p["attribute"] == 1 and children.get(p["id"], 0) == 0]
    dups = []
    for p in pls:
        if p["attribute"] != 0 or p["count"] < 2:
            continue
        ids = lib.playlist_track_ids(p["id"])
        c = Counter(ids)
        extra = sum(n - 1 for n in c.values() if n > 1)
        if extra:
            dups.append({**p, "duplicates": extra,
                         "tracks": [lib.track(i)["title"] if lib.track(i) else i for i, n in c.items() if n > 1]})
    return {"empty": empty, "empty_folders": empty_folders, "duplicate_entries": dups}


def fix(lib: Library, delete_ids: list[str], dedupe_ids: list[str]) -> dict:
    from pyrekordbox.masterdb import models as m

    deleted = removed = 0
    with lib.writing("Nettoyage des playlists") as db:
        for pid in dedupe_ids:
            seen = set()
            rows = db.query(m.DjmdSongPlaylist).filter_by(PlaylistID=str(pid)).order_by(m.DjmdSongPlaylist.TrackNo).all()
            for row in rows:
                if row.ContentID in seen:
                    db.delete(row)
                    removed += 1
                else:
                    seen.add(row.ContentID)
            db.flush()
            lib._renumber(db, m.DjmdSongPlaylist, "PlaylistID", [str(pid)])
        for pid in delete_ids:
            pl = db.get_playlist(ID=str(pid))
            if pl is not None:
                db.delete_playlist(pl)
                deleted += 1
    return {"deleted_playlists": deleted, "removed_entries": removed}
