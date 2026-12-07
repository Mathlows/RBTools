"""Normalisation de texte pour comparer titres / artistes."""
from __future__ import annotations

import re
import unicodedata

_FEAT = re.compile(r"\s*[\(\[]?\b(feat\.?|ft\.?|featuring)\s+[^\)\]]*[\)\]]?", re.I)
_ORIGINAL = re.compile(r"\s*[\(\[]\s*original( mix)?\s*[\)\]]", re.I)
_PUNCT = re.compile(r"[^\w\s]")


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def norm(s: str) -> str:
    s = strip_accents(s or "").lower().replace("&", " and ")
    s = _PUNCT.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip()


def norm_title(title: str) -> str:
    t = _ORIGINAL.sub("", title or "")
    t = _FEAT.sub(" ", t)
    return norm(t)


def norm_artist(artist: str) -> str:
    a = _FEAT.sub(" ", artist or "")
    parts = re.split(r"\s*(?:,|&|\band\b|\bx\b|\bvs\.?\b|/)\s*", strip_accents(a).lower())
    parts = sorted(p for p in (norm(x) for x in parts) if p)
    return " ".join(parts)


def split_filename(stem: str) -> tuple[str, str]:
    """« Artiste - Titre » -> (artiste, titre). Sans tiret : ("", stem)."""
    stem = re.sub(r"^\d{1,3}[\s._-]+", "", stem).replace("_", " ").strip()
    if " - " in stem:
        a, t = stem.split(" - ", 1)
        return a.strip(), t.strip()
    return "", stem.strip()
