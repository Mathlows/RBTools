"""Finder de doublons.

Regroupe les morceaux par (artiste, titre) normalisés et durée proche. Dans chaque groupe :
- le morceau « à garder » est celui qui a le plus de vécu (cues, lectures, playlists, My Tags,
  note), puis la meilleure qualité ;
- les autres sont « supprimables », et marqués « sans risque » s'ils n'ont jamais été joués,
  n'ont aucun cue et ne sont dans aucune playlist. Ces groupes remontent en premier.
"""
from __future__ import annotations

import os
import re
from collections import defaultdict

from ..core.library import Library
from ..core.text import norm_artist, norm_title, split_filename

QUALITY = {".wav": 3, ".aif": 3, ".aiff": 3, ".flac": 3, ".alac": 3}


def quality_score(t: dict) -> int:
    if t["ext"] in QUALITY:
        return 400
    return min(t["bitrate"] or 0, 320)


def keep_score(t: dict) -> tuple:
    life = (t["hotcues"] * 3 + t["memcues"] + t["plays"] * 2 + len(t["playlists"]) * 3
            + t["mytags"] + (t["rating"] > 0))
    return (t["exists"], life, quality_score(t), -int(re.sub(r"\D", "", t["added"] or "")[:8] or 99999999))


def is_disposable(t: dict) -> bool:
    return t["plays"] == 0 and not t["last_played"] and t["hotcues"] + t["memcues"] == 0 and not t["playlists"]


def _key(t: dict) -> tuple[str, str]:
    artist, title = t["artist"], t["title"]
    if not title:
        fa, ft = split_filename(os.path.splitext(t["filename"])[0])
        artist, title = artist or fa, ft
    return norm_artist(artist), norm_title(title)


def find_duplicates(lib: Library, tolerance: int = 3) -> list[dict]:
    buckets: dict[tuple, list[dict]] = defaultdict(list)
    for t in lib.tracks():
        a, ti = _key(t)
        if not ti:
            continue
        buckets[(a, ti)].append(t)

    groups = []
    for (a, ti), items in buckets.items():
        if len(items) < 2:
            continue
        # Découpe par durée : 2 morceaux à plus de `tolerance` s d'écart ne sont pas des doublons
        items.sort(key=lambda t: t["length"])
        clusters: list[list[dict]] = []
        for t in items:
            if clusters and (not t["length"] or not clusters[-1][-1]["length"]
                             or t["length"] - clusters[-1][-1]["length"] <= tolerance):
                clusters[-1].append(t)
            else:
                clusters.append([t])
        for cl in clusters:
            if len(cl) < 2:
                continue
            ranked = sorted(cl, key=keep_score, reverse=True)
            keeper = ranked[0]
            keeper_path = os.path.normcase(keeper["path"])
            members = []
            for t in ranked:
                shared = t is not keeper and os.path.normcase(t["path"]) == keeper_path
                members.append({**t, "keep": t is keeper, "disposable": is_disposable(t),
                                "same_file_as_keeper": shared})
            removable = [m for m in members if not m["keep"]]
            freed = sum(m["size"] for m in removable if m["exists"] and not m["same_file_as_keeper"])
            groups.append({
                "key": f"{a} — {ti}",
                "label": f"{keeper['artist']} — {keeper['title']}".strip(" —"),
                "keeper": keeper["id"],
                "members": members,
                "safe": all(m["disposable"] for m in removable),
                "disposable_count": sum(m["disposable"] for m in removable),
                "freed": freed,
            })
    groups.sort(key=lambda g: (not g["safe"], -g["disposable_count"], -g["freed"], g["label"].lower()))
    return groups


def resolve(lib: Library, decisions: list[dict], merge: bool = True, trash: bool = True) -> dict:
    """decisions = [{"keeper": id, "remove": [id, ...]}, ...] — tout en une seule transaction."""
    all_remove: list[str] = []
    with lib.writing(f"Doublons : suppression de {sum(len(d['remove']) for d in decisions)} morceaux") as db:
        for d in decisions:
            remove = [str(r) for r in d.get("remove", []) if str(r) != str(d["keeper"])]
            if not remove:
                continue
            if merge:
                lib.merge_into(db, d["keeper"], remove)
            all_remove.extend(remove)
        db.flush()
        files = lib.delete_tracks(db, all_remove)
    res = lib.trash_files(files) if trash else {"trashed": [], "errors": [], "freed": 0}
    res["removed"] = len(all_remove)
    return res

