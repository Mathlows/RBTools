"""Morceaux non analysés ou suspects (BPM 0, pas de tonalité, BPM doublé/divisé...)."""
from __future__ import annotations

from ..core.library import Library


def find_issues(lib: Library, bpm_min: float = 80, bpm_max: float = 180) -> list[dict]:
    out = []
    for t in lib.tracks():
        issues = []
        if not t["analysed"]:
            issues.append("Non analysé")
        if not t["bpm"]:
            issues.append("Pas de BPM")
        elif t["bpm"] < bpm_min:
            issues.append(f"BPM suspect ({t['bpm']:g}) : peut-être {t['bpm'] * 2:g} ?")
        elif t["bpm"] > bpm_max:
            issues.append(f"BPM suspect ({t['bpm']:g}) : peut-être {t['bpm'] / 2:g} ?")
        if not t["key"]:
            issues.append("Pas de tonalité")
        if not t["length"]:
            issues.append("Durée inconnue")
        if issues:
            out.append({**t, "issues": issues})
    out.sort(key=lambda t: (-len(t["issues"]), t["artist"].lower()))
    return out
