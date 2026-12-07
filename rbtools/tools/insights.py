"""Statistiques, comparaison clé USB / bibliothèque, wishlist."""
from __future__ import annotations

import csv
import difflib
import io
import os
from collections import Counter

from ..core.fileops import AUDIO_EXTS
from ..core.library import Library
from ..core.text import norm, norm_artist, norm_title


# ---------------------------------------------------------------- statistiques
def stats(lib: Library) -> dict:
    ts = lib.tracks()
    bpm_buckets = Counter()
    for t in ts:
        if t["bpm"]:
            b = int(t["bpm"] // 5 * 5)
            bpm_buckets[f"{b}-{b + 4}"] += 1
    years = Counter((t["added"] or "????")[:4] for t in ts)
    return {
        "count": len(ts),
        "size": sum(t["size"] for t in ts),
        "duration": sum(t["length"] for t in ts),
        "missing": sum(not t["exists"] for t in ts),
        "never_played": sum(t["plays"] == 0 for t in ts),
        "formats": Counter(t["filetype"] for t in ts).most_common(),
        "format_size": sorted(((k, sum(t["size"] for t in ts if t["filetype"] == k))
                               for k in {t["filetype"] for t in ts}), key=lambda x: -x[1]),
        "genres": Counter(t["genre"] or "(sans genre)" for t in ts).most_common(15),
        "keys": Counter(t["key"] or "(aucune)" for t in ts).most_common(24),
        "bpm": sorted(bpm_buckets.items(), key=lambda kv: int(kv[0].split("-")[0])),
        "added_per_year": sorted(years.items()),
        "top_played": [{"artist": t["artist"], "title": t["title"], "plays": t["plays"]}
                       for t in sorted(ts, key=lambda t: -t["plays"])[:15] if t["plays"]],
        "top_artists": Counter(t["artist"] for t in ts if t["artist"]).most_common(15),
    }


# ---------------------------------------------------------------- clé USB
def compare_usb(lib: Library, usb_root: str, playlist_id: str | None = None) -> dict:
    """Compare les fichiers audio d'une clé exportée (dossier Contents) avec la bibliothèque."""
    root = usb_root
    contents = os.path.join(root, "Contents")
    scan_root = contents if os.path.isdir(contents) else root
    if not os.path.isdir(scan_root):
        raise FileNotFoundError(f"Dossier introuvable : {usb_root}")
    usb: dict[str, dict] = {}
    for dp, dns, fns in os.walk(scan_root):
        dns[:] = [d for d in dns if not d.startswith(".")]
        for f in fns:
            if os.path.splitext(f)[1].lower() in AUDIO_EXTS and not f.startswith("._"):
                p = os.path.join(dp, f)
                usb[f.lower()] = {"path": p, "filename": f, "size": os.path.getsize(p)}
    tracks = lib.tracks()
    if playlist_id:
        ids = set(lib.playlist_track_ids(playlist_id))
        tracks = [t for t in tracks if t["id"] in ids]
    lib_names = {t["filename"].lower(): t for t in tracks}
    only_usb = [v for k, v in usb.items() if k not in {t["filename"].lower() for t in lib.tracks()}]
    only_lib = [t for k, t in lib_names.items() if k not in usb]
    return {"usb_count": len(usb), "lib_count": len(tracks), "only_usb": sorted(only_usb, key=lambda x: x["filename"]),
            "only_library": sorted(only_lib, key=lambda t: (t["artist"].lower(), t["title"].lower()))}


# ---------------------------------------------------------------- wishlist
def parse_wishlist(text: str) -> list[dict]:
    text = text.strip()
    rows: list[dict] = []
    first = text.splitlines()[0].lower() if text else ""
    if ("," in first or ";" in first or "\t" in first) and any(h in first for h in ("track", "title", "titre", "name")):
        dialect = csv.Sniffer().sniff(text.splitlines()[0], delimiters=",;\t")
        for r in csv.DictReader(io.StringIO(text), dialect=dialect):
            low = {k.lower().strip(): (v or "") for k, v in r.items() if k}
            title = next((v for k, v in low.items() if k in ("track name", "title", "titre", "name", "track")), "")
            artist = next((v for k, v in low.items() if "artist" in k or "artiste" in k), "")
            if title:
                rows.append({"artist": artist.replace(";", ", "), "title": title})
        return rows
    for line in text.splitlines():
        line = line.strip().lstrip("-•*0123456789. ").strip()
        if not line:
            continue
        for sep in (" - ", " – ", " — "):
            if sep in line:
                a, t = line.split(sep, 1)
                rows.append({"artist": a.strip(), "title": t.strip()})
                break
        else:
            rows.append({"artist": "", "title": line})
    return rows


def match_wishlist(lib: Library, text: str) -> list[dict]:
    wanted = parse_wishlist(text)
    index = [(norm_artist(t["artist"]), norm_title(t["title"]), t) for t in lib.tracks()]
    exact = {}
    for a, ti, t in index:
        exact.setdefault((a, ti), t)
    out = []
    for w in wanted:
        a, ti = norm_artist(w["artist"]), norm_title(w["title"])
        hit = exact.get((a, ti))
        score = 1.0 if hit else 0.0
        if not hit:
            target = f"{a} {ti}".strip()
            best = None
            for ia, it, t in index:
                if ti and it and ti[:3] != it[:3] and a and ia and a[:2] != ia[:2]:
                    continue
                cand = f"{ia} {it}".strip() if a else it
                r = difflib.SequenceMatcher(None, target if a else ti, cand).ratio()
                if not best or r > best[0]:
                    best = (r, t)
            if best and best[0] >= 0.8:
                score, hit = best
        out.append({**w, "found": bool(hit), "score": round(score, 2),
                    "match": {"id": hit["id"], "artist": hit["artist"], "title": hit["title"]} if hit else None,
                    "search": norm(f"{w['artist']} {w['title']}")})
    return out
