"""SMASH or PASS : trier ses morceaux un par un (→ garder, ← jeter).

La session est enregistrée sur le disque : on peut fermer et reprendre plus tard.
À la fin, les SMASH et les PASS vont dans deux playlists (dossier RBTools), et on peut
envoyer tous les PASS à la corbeille en un clic.
"""
from __future__ import annotations

import json
import random

from ..core.library import Library
from ..core.settings import app_dir
from . import playlists as pl_tools

def _state_file():
    return app_dir() / "smash.json"


def _load() -> dict:
    if _state_file().exists():
        try:
            return json.loads(_state_file().read_text("utf-8"))
        except ValueError:
            pass
    return {}


def _save(s: dict) -> None:
    _state_file().write_text(json.dumps(s), "utf-8")


def sources(lib: Library) -> list[dict]:
    out = [{"id": f"rule:{r['rule']}", "name": r["name"], "count": r["count"]} for r in pl_tools.preview(lib)]
    out.insert(0, {"id": "all", "name": "Toute la collection", "count": len(lib.tracks())})
    for p in lib.playlists():
        if p["attribute"] == 0 and p["count"]:
            out.append({"id": f"pl:{p['id']}", "name": f"Playlist : {p['name']}", "count": p["count"]})
    return out


def start(lib: Library, source: str, shuffle: bool = True) -> dict:
    tracks = lib.tracks()
    if source.startswith("rule:"):
        _, fn = pl_tools.RULES[source[5:]]
        ids = [t["id"] for t in tracks if fn(t)]
    elif source.startswith("pl:"):
        ids = lib.playlist_track_ids(source[3:])
    else:
        ids = [t["id"] for t in tracks]
    ids = [i for i in dict.fromkeys(ids) if (t := lib.track(i)) and t["exists"]]
    if shuffle:
        random.shuffle(ids)
    s = {"source": source, "queue": ids, "index": 0, "decisions": {}, "history": []}
    _save(s)
    return state(lib)


def state(lib: Library) -> dict:
    s = _load()
    if not s:
        return {"active": False}
    q, i = s["queue"], s["index"]
    cur = lib.track(q[i]) if i < len(q) else None
    nxt = lib.track(q[i + 1]) if i + 1 < len(q) else None
    vals = list(s["decisions"].values())
    return {"active": True, "source": s["source"], "index": i, "total": len(q), "current": cur, "next": nxt,
            "smash": vals.count("smash"), "pass": vals.count("pass"), "done": i >= len(q)}


def decide(lib: Library, verdict: str) -> dict:
    s = _load()
    if not s or s["index"] >= len(s["queue"]):
        return state(lib)
    cid = s["queue"][s["index"]]
    if verdict in ("smash", "pass"):
        s["decisions"][cid] = verdict
    s["history"].append(cid)
    s["index"] += 1
    _save(s)
    return state(lib)


def undo(lib: Library) -> dict:
    s = _load()
    if s and s["history"]:
        cid = s["history"].pop()
        s["decisions"].pop(cid, None)
        s["index"] = max(0, s["index"] - 1)
        _save(s)
    return state(lib)


def results(lib: Library) -> dict:
    s = _load()
    d = s.get("decisions", {})
    get = lambda v: [lib.track(i) for i, x in d.items() if x == v and lib.track(i)]  # noqa: E731
    return {"smash": get("smash"), "pass": get("pass")}


def finish(lib: Library, make_playlists: bool = True, trash_pass: bool = False) -> dict:
    r = results(lib)
    smash_ids = [t["id"] for t in r["smash"]]
    pass_ids = [t["id"] for t in r["pass"]]
    out: dict = {"smash": len(smash_ids), "pass": len(pass_ids), "removed": 0, "freed": 0, "errors": []}
    files: list[str] = []
    if (make_playlists and (smash_ids or pass_ids)) or (trash_pass and pass_ids):
        reason = f"SMASH or PASS : {len(smash_ids)} SMASH, {len(pass_ids)} PASS" + (" (PASS supprimés)" if trash_pass else "")
        with lib.writing(reason) as db:  # une seule transaction = une seule sauvegarde
            if make_playlists and smash_ids:
                lib.create_playlist_with(db, "SMASH", smash_ids, replace=False)
            if make_playlists and pass_ids and not trash_pass:
                lib.create_playlist_with(db, "PASS", pass_ids, replace=False)
            if trash_pass and pass_ids:
                db.flush()
                files = lib.delete_tracks(db, pass_ids)
                out["removed"] = len(pass_ids)
    if files:
        res = lib.trash_files(files)
        out.update(freed=res["freed"], errors=res["errors"])
    if _state_file().exists():
        _state_file().unlink()
    return out


def reset() -> None:
    if _state_file().exists():
        _state_file().unlink()
