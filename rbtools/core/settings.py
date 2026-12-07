"""Réglages persistants de RB Tools (dossier de données propre à chaque OS)."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    # Chemin de master.db. Vide = détection automatique (Rekordbox 7 puis 6).
    "db_path": "",
    # Dossiers de musique à scanner (fichiers orphelins, fichiers manquants).
    "music_folders": [],
    # Nombre de sauvegardes de master.db conservées (les plus anciennes sont effacées).
    "backup_keep": 3,
    # Conversion : envoyer le fichier d'origine (.wav/.flac...) à la corbeille.
    "convert_trash_original": True,
    # Modèle de renommage des fichiers.
    "rename_pattern": "{artist} - {title}",
}


def app_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        d = base / "RBTools"
    elif sys.platform == "darwin":
        d = Path.home() / "Library" / "Application Support" / "RBTools"
    else:
        d = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "rbtools"
    override = os.environ.get("RBTOOLS_HOME")
    if override:
        d = Path(override)
    d.mkdir(parents=True, exist_ok=True)
    return d


class Settings:
    def __init__(self, path: Path | None = None):
        self.path = path or app_dir() / "settings.json"
        self.data: dict[str, Any] = dict(DEFAULTS)
        if self.path.exists():
            try:
                self.data.update(json.loads(self.path.read_text("utf-8")))
            except (OSError, ValueError):
                pass

    def __getitem__(self, key: str) -> Any:
        return self.data.get(key, DEFAULTS.get(key))

    def update(self, values: dict[str, Any]) -> None:
        for k, v in values.items():
            if k in DEFAULTS:
                self.data[k] = v
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), "utf-8")
