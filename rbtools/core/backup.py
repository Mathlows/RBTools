"""Sauvegardes de la base Rekordbox.

On ne sauvegarde QUE la base (master.db + masterPlaylists6.xml), jamais les fichiers
audio : une sauvegarde pèse donc la taille de master.db (souvent 20 à 300 Mo), et on
n'en garde que les N dernières (3 par défaut).
"""
from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

FILES = ("master.db", "masterPlaylists6.xml")


class BackupManager:
    def __init__(self, root: Path, keep: int = 3):
        self.root = root
        self.keep = max(1, int(keep))
        self.root.mkdir(parents=True, exist_ok=True)

    def create(self, db_path: Path, reason: str = "") -> Path:
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        dest = self.root / stamp
        n = 1
        while dest.exists():
            n += 1
            dest = self.root / f"{stamp}_{n}"
        dest.mkdir(parents=True)
        db_path = Path(db_path)
        shutil.copy2(db_path, dest / "master.db")
        xml = db_path.parent / "masterPlaylists6.xml"
        if xml.exists():
            shutil.copy2(xml, dest / "masterPlaylists6.xml")
        (dest / "reason.txt").write_text(reason or "", "utf-8")
        self.prune()
        return dest

    def list(self) -> list[dict]:
        out = []
        for d in sorted(self.root.iterdir(), reverse=True):
            if not d.is_dir() or not (d / "master.db").exists():
                continue
            size = sum(f.stat().st_size for f in d.iterdir() if f.is_file())
            reason = (d / "reason.txt").read_text("utf-8") if (d / "reason.txt").exists() else ""
            out.append({"name": d.name, "size": size, "reason": reason, "path": str(d)})
        return out

    def total_size(self) -> int:
        return sum(b["size"] for b in self.list())

    def prune(self) -> None:
        for b in self.list()[self.keep:]:
            shutil.rmtree(b["path"], ignore_errors=True)

    def restore(self, name: str, db_path: Path) -> None:
        src = self.root / name
        if not (src / "master.db").exists() or "/" in name or "\\" in name or ".." in name:
            raise FileNotFoundError(name)
        db_path = Path(db_path)
        # Sauvegarde de l'état actuel avant restauration, au cas où.
        self.create(db_path, f"Avant restauration de {name}")
        shutil.copy2(src / "master.db", db_path)
        if (src / "masterPlaylists6.xml").exists():
            shutil.copy2(src / "masterPlaylists6.xml", db_path.parent / "masterPlaylists6.xml")
