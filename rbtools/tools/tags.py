"""Nettoyage des tags (titre / artiste) et renommage / rangement des fichiers."""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

from ..core.fileops import safe_filename, unique_path
from ..core.library import Library
from ..core.text import split_filename

_FEAT = re.compile(r"\s+(?:ft\.?|feat\.?|featuring|Feat\.?|Ft\.?|FEAT\.?|FT\.?)\s+", re.I)
_FEAT_PAREN = re.compile(r"\(\s*(?:ft\.?|feat\.?|featuring)\s+", re.I)
_ORIGINAL = re.compile(r"\s*[\(\[]\s*original( mix)?\s*[\)\]]", re.I)
_SMALL = {"a", "an", "and", "de", "des", "du", "et", "la", "le", "les", "of", "the", "to", "vs", "x", "in", "on"}


def smart_case(s: str) -> str:
    words = s.split(" ")
    out = []
    for i, w in enumerate(words):
        lw = w.lower()
        if i and lw in _SMALL:
            out.append(lw)
        elif lw in ("feat.", "ft."):
            out.append("feat.")
        else:
            out.append(re.sub(r"^([^\w]*)(\w)", lambda m: m.group(1) + m.group(2).upper(), lw, count=1))
    return " ".join(out)


def clean(s: str, remove_original: bool) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    s = _FEAT.sub(" feat. ", s)
    s = _FEAT_PAREN.sub("(feat. ", s)
    if remove_original:
        s = _ORIGINAL.sub("", s)
    parts = re.split(r"( feat\. |\(feat\. | - | \()", s)
    for i, part in enumerate(parts):
        letters = [c for c in part if c.isalpha()]
        if len(letters) > 3 and (all(c.isupper() for c in letters) or all(c.islower() for c in letters)):
            parts[i] = smart_case(part)
    return "".join(parts).strip()


def suggest(lib: Library, remove_original: bool = False, fix_case: bool = True) -> list[dict]:
    out = []
    for t in lib.tracks():
        title, artist = t["title"], t["artist"]
        reasons = []
        if not title or not artist:
            fa, ft = split_filename(Path(t["filename"]).stem)
            if not title and ft:
                title = ft
                reasons.append("titre depuis le nom de fichier")
            if not artist and fa:
                artist = fa
                reasons.append("artiste depuis le nom de fichier")
        new_title = clean(title, remove_original) if fix_case else title
        new_artist = clean(artist, False) if fix_case else artist
        if new_title != title or new_artist != artist:
            reasons.append("mise en forme")
        if new_title != t["title"] or new_artist != t["artist"]:
            out.append({"id": t["id"], "path": t["path"], "old_title": t["title"], "old_artist": t["artist"],
                        "title": new_title, "artist": new_artist, "reasons": reasons})
    return out


def _write_file_tags(path: str, title: str | None, artist: str | None) -> None:
    import mutagen

    f = mutagen.File(path, easy=True)
    if f is None:
        raise ValueError("format non supporté")
    if f.tags is None:
        f.add_tags()
    if title is not None:
        f.tags["title"] = title
    if artist is not None:
        f.tags["artist"] = artist
    f.save()


def apply(lib: Library, changes: list[dict], write_files: bool = False) -> dict:
    errors = []
    with lib.writing(f"Tags : {len(changes)} morceaux modifiés") as db:
        for ch in changes:
            c = db.get_content(ID=str(ch["id"]))
            if c is None:
                continue
            if ch.get("title") is not None:
                c.Title = ch["title"]
            if ch.get("artist") is not None:
                name = ch["artist"].strip()
                c.ArtistID = (db.get_artist(Name=name).first() or db.add_artist(name)).ID if name else None
    if write_files:
        for ch in changes:
            t = lib.track(str(ch["id"]))
            if t and t["exists"]:
                try:
                    _write_file_tags(t["path"], ch.get("title"), ch.get("artist"))
                except Exception as exc:
                    errors.append(f"{t['filename']} : {exc}")
    return {"updated": len(changes), "errors": errors}


def missing_artwork(lib: Library) -> list[dict]:
    return [t for t in lib.tracks() if not t["image"]]


# ---------------------------------------------------------------- renommage / rangement
FIELDS = ("artist", "title", "album", "genre", "label", "year", "bpm", "key", "remixer")


def _render(pattern: str, t: dict) -> str:
    vals = {f: str(t.get(f) or "") for f in FIELDS}
    vals["bpm"] = f"{t['bpm']:g}" if t["bpm"] else ""
    vals["year"] = str(t["year"] or "")
    out = pattern
    for k, v in vals.items():
        out = out.replace("{" + k + "}", v)
    return out


def preview_rename(lib: Library, pattern: str, folder_pattern: str = "", root: str = "",
                   ids: list[str] | None = None) -> list[dict]:
    """pattern : « {artist} - {title} » ; folder_pattern : « {genre}/{year} » (optionnel, relatif à root)."""
    sel = set(ids) if ids else None
    out, planned = [], set()
    for t in lib.tracks():
        if (sel and t["id"] not in sel) or not t["exists"]:
            continue
        if not t["title"]:
            continue
        stem = safe_filename(_render(pattern, t).strip(" -_") or Path(t["path"]).stem)
        folder = Path(t["path"]).parent
        if folder_pattern and root:
            parts = [safe_filename(p.strip()) if p.strip() else "Inconnu" for p in _render(folder_pattern, t).split("/")]
            folder = Path(root).joinpath(*parts)
        new = folder / f"{stem}{t['ext']}"
        if os.path.normcase(str(new)) == os.path.normcase(t["path"]):
            continue
        key = os.path.normcase(str(new))
        conflict = key in planned or (new.exists() and not os.path.samefile(new, t["path"]))
        planned.add(key)
        out.append({"id": t["id"], "old": t["path"], "new": str(new), "conflict": conflict})
    return out


def apply_rename(lib: Library, moves: list[dict]) -> dict:
    """Déplace / renomme les fichiers puis met à jour la base. En cas d'erreur sur la base,
    les fichiers sont remis à leur place."""
    from collections import Counter

    done: list[tuple[str, str, str]] = []
    errors = []
    usage = Counter(os.path.normcase(os.path.normpath(t["path"])) for t in lib.tracks() if t["path"])
    try:
        with lib.writing(f"Renommage de {len(moves)} fichiers") as db:
            for mv in moves:
                src, dst = Path(mv["old"]), Path(mv["new"])
                if not src.exists():
                    errors.append(f"Introuvable : {src}")
                    continue
                if usage[os.path.normcase(os.path.normpath(str(src)))] > 1:
                    errors.append(f"Fichier partagé par plusieurs morceaux, ignoré : {src.name}")
                    continue
                if dst.exists() and os.path.normcase(str(dst)) != os.path.normcase(str(src)):
                    dst = unique_path(dst)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dst))
                done.append((str(mv["id"]), str(src), str(dst)))
                lib.set_content_path(db, mv["id"], dst)
    except Exception:
        for _, src, dst in reversed(done):
            try:
                shutil.move(dst, src)
            except Exception:
                pass
        raise
    return {"renamed": len(done), "errors": errors}
