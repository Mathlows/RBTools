"""Accès à la bibliothèque Rekordbox 6 / 7 (master.db) via pyrekordbox.

- Lecture : un « instantané » de tous les morceaux sous forme de dicts, chargé en
  quelques requêtes SQL (rapide même avec 50 000 morceaux).
- Écriture : uniquement dans `Library.writing()`, qui refuse si Rekordbox est ouvert,
  sauvegarde la base avant, commit (ou annule en cas d'erreur) puis recharge.
"""
from __future__ import annotations

import datetime as dt
import inspect
import os
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator

from sqlalchemy import text

from .backup import BackupManager
from .fileops import to_trash
from .settings import Settings, app_dir

FILETYPE_NAMES = {0: "?", 1: "MP3", 3: "MP4", 4: "M4A", 5: "FLAC", 6: "ALAC", 11: "WAV", 12: "AIFF", 16: "VIDEO"}
FOLDER_NAME = "RBTools"


class RekordboxRunningError(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Rekordbox est ouvert : ferme-le avant de modifier la bibliothèque.")


def rekordbox_running() -> bool:
    if os.environ.get("RBTOOLS_IGNORE_RUNNING"):
        return False
    from pyrekordbox.utils import get_rekordbox_pid

    try:
        return bool(get_rekordbox_pid())
    except Exception:
        return False


def _int(v: Any, default: int = 0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def native_path(p: str | None) -> str:
    """Chemin tel que stocké par Rekordbox (C:/... ou /Users/...) -> chemin de l'OS."""
    if not p:
        return ""
    return os.path.normpath(p) if os.name == "nt" else p


class Library:
    def __init__(self, settings: Settings | None = None, db_path: str | None = None, unlock: bool = True):
        self.settings = settings or Settings()
        self.lock = threading.RLock()
        self.unlock = unlock
        self._explicit_path = db_path
        self.db = None
        self.db_path: Path | None = None
        self.error: str | None = None
        self._tracks: list[dict] = []
        self._by_id: dict[str, dict] = {}
        self.backups = BackupManager(app_dir() / "backups", self.settings["backup_keep"])
        self.open()

    # ------------------------------------------------------------------ ouverture
    def open(self) -> None:
        from pyrekordbox import MasterDatabase

        with self.lock:
            if self.db is not None:
                try:
                    self.db.close()
                except Exception:
                    pass
                self.db = None
            path = self._explicit_path or self.settings["db_path"] or None
            try:
                self.db = MasterDatabase(path=path, unlock=self.unlock)
                self.db_path = Path(str(self.db.engine.url.database))
                self.error = None
                self.reload()
            except Exception as exc:  # base introuvable, clé, etc.
                self.db = None
                self.error = f"{type(exc).__name__}: {exc}"

    @property
    def ok(self) -> bool:
        return self.db is not None

    def status(self) -> dict:
        return {
            "ok": self.ok,
            "error": self.error,
            "db_path": str(self.db_path) if self.db_path else None,
            "db_size": self.db_path.stat().st_size if self.db_path and self.db_path.exists() else 0,
            "rekordbox_running": rekordbox_running(),
            "tracks": len(self._tracks),
            "backups": self.backups.list(),
            "backups_size": self.backups.total_size(),
        }

    # ------------------------------------------------------------------ lecture
    def _rows(self, sql: str, **params: Any) -> list:
        return list(self.db.session.execute(text(sql), params))

    def reload(self) -> None:
        with self.lock:
            if self.db is None:
                return
            self.db.session.expire_all()
            cues: dict[str, list[int]] = {}
            for cid, kind, n in self._rows(
                "SELECT ContentID, CASE WHEN Kind > 0 THEN 1 ELSE 0 END, COUNT(*) FROM djmdCue "
                "WHERE rb_local_deleted = 0 GROUP BY ContentID, CASE WHEN Kind > 0 THEN 1 ELSE 0 END"
            ):
                cues.setdefault(cid, [0, 0])[kind] += n
            playlists: dict[str, list[str]] = {}
            for cid, name in self._rows(
                "SELECT sp.ContentID, p.Name FROM djmdSongPlaylist sp JOIN djmdPlaylist p ON p.ID = sp.PlaylistID "
                "WHERE sp.rb_local_deleted = 0 AND p.rb_local_deleted = 0"
            ):
                playlists.setdefault(cid, []).append(name)
            last_played: dict[str, str] = {}
            for cid, ts in self._rows(
                "SELECT ContentID, MAX(created_at) FROM djmdSongHistory WHERE rb_local_deleted = 0 GROUP BY ContentID"
            ):
                last_played[cid] = str(ts)[:19] if ts else ""
            mytags: dict[str, int] = {}
            for cid, n in self._rows(
                "SELECT ContentID, COUNT(*) FROM djmdSongMyTag WHERE rb_local_deleted = 0 GROUP BY ContentID"
            ):
                mytags[cid] = n

            rows = self._rows(
                """
                SELECT c.ID, c.UUID, c.Title, a.Name, al.Name, g.Name, l.Name, r.Name, c.BPM, k.ScaleName,
                       c.Length, c.FolderPath, c.FileType, c.BitRate, c.SampleRate, c.BitDepth, c.FileSize,
                       c.DJPlayCount, c.Rating, col.Commnt, c.Commnt, c.DateCreated, c.ReleaseYear, c.ImagePath,
                       c.Analysed, c.ServiceID, c.created_at, c.AnalysisDataPath
                FROM djmdContent c
                LEFT JOIN djmdArtist a ON a.ID = c.ArtistID
                LEFT JOIN djmdAlbum al ON al.ID = c.AlbumID
                LEFT JOIN djmdGenre g ON g.ID = c.GenreID
                LEFT JOIN djmdLabel l ON l.ID = c.LabelID
                LEFT JOIN djmdArtist r ON r.ID = c.RemixerID
                LEFT JOIN djmdKey k ON k.ID = c.KeyID
                LEFT JOIN djmdColor col ON col.ID = c.ColorID
                WHERE c.rb_local_deleted = 0
                """
            )
            tracks = []
            for (cid, uid, title, artist, album, genre, label, remixer, bpm, key, length, folder, ftype, bitrate,
                 srate, bdepth, size, plays, rating, color, comment, added, year, image, analysed, service,
                 created, anlz) in rows:
                folder = folder or ""
                # On ignore les samples fournis avec Rekordbox et les morceaux de streaming.
                if "/PioneerDJ/Sampler/" in folder or _int(service) != 0 or "://" in folder:
                    continue
                path = native_path(folder)
                c = cues.get(cid, [0, 0])
                ext = os.path.splitext(folder)[1].lower()
                tracks.append({
                    "id": cid, "uuid": uid, "title": title or "", "artist": artist or "", "album": album or "",
                    "genre": genre or "", "label": label or "", "remixer": remixer or "",
                    "bpm": round(_int(bpm) / 100, 2), "key": key or "", "length": _int(length),
                    "path": path, "filename": os.path.basename(folder), "ext": ext,
                    "filetype": FILETYPE_NAMES.get(_int(ftype), str(ftype)), "bitrate": _int(bitrate),
                    "samplerate": _int(srate), "bitdepth": _int(bdepth), "size": _int(size),
                    "plays": _int(plays), "rating": _int(rating), "color": color or "", "comment": comment or "",
                    "added": str(added or created or "")[:10], "year": _int(year), "image": image or "",
                    "analysed": _int(analysed), "hotcues": c[1], "memcues": c[0],
                    "playlists": playlists.get(cid, []), "mytags": mytags.get(cid, 0),
                    "last_played": last_played.get(cid, ""), "anlz": anlz or "",
                    "exists": bool(path) and os.path.exists(path),
                })
            self._tracks = tracks
            self._by_id = {t["id"]: t for t in tracks}

    def tracks(self) -> list[dict]:
        return self._tracks

    def track(self, cid: str) -> dict | None:
        return self._by_id.get(str(cid))

    def playlists(self) -> list[dict]:
        with self.lock:
            counts = dict(self._rows(
                "SELECT PlaylistID, COUNT(*) FROM djmdSongPlaylist WHERE rb_local_deleted = 0 GROUP BY PlaylistID"))
            out = []
            for pid, name, attr, parent, seq in self._rows(
                "SELECT ID, Name, Attribute, ParentID, Seq FROM djmdPlaylist WHERE rb_local_deleted = 0 ORDER BY Seq"
            ):
                out.append({"id": pid, "name": name, "attribute": _int(attr), "parent": parent,
                            "count": counts.get(pid, 0)})
            return out

    def playlist_track_ids(self, pid: str) -> list[str]:
        with self.lock:
            return [r[0] for r in self._rows(
                "SELECT ContentID FROM djmdSongPlaylist WHERE PlaylistID = :p AND rb_local_deleted = 0 ORDER BY TrackNo",
                p=str(pid))]

    def artwork_path(self, cid: str) -> Path | None:
        t = self.track(cid)
        if not t or not t["image"] or self.db is None:
            return None
        p = self.db.share_directory / t["image"].lstrip("/\\")
        return p if p.exists() else None

    # ------------------------------------------------------------------ écriture
    @contextmanager
    def writing(self, reason: str) -> Iterator[Any]:
        """Bloc d'écriture : vérifie Rekordbox, sauvegarde, commit/rollback, recharge."""
        with self.lock:
            if self.db is None:
                raise RuntimeError(self.error or "Base Rekordbox non ouverte")
            if rekordbox_running():
                raise RekordboxRunningError()
            self.backups.keep = max(1, _int(self.settings["backup_keep"], 3))
            self.backups.create(self.db_path, reason)
            try:
                yield self.db
                self.db.commit()
            except Exception:
                self.db.rollback()
                raise
            finally:
                self.reload()

    def restore_backup(self, name: str) -> None:
        with self.lock:
            if rekordbox_running():
                raise RekordboxRunningError()
            if self.db is not None:
                self.db.close()
                self.db = None
            self.backups.restore(name, self.db_path)
            self.open()

    # --- helpers utilisés à l'intérieur de writing() -------------------------------
    @staticmethod
    def _content_models() -> list[type]:
        import pyrekordbox.masterdb.models as m

        return [c for _, c in inspect.getmembers(m, inspect.isclass)
                if getattr(c, "__tablename__", None) and hasattr(c, "ContentID")]

    def _renumber(self, db: Any, model: type, group_field: str, group_ids: Iterable[str]) -> None:
        now = dt.datetime.now()
        for gid in set(group_ids):
            rows = (db.query(model).filter(getattr(model, group_field) == gid)
                    .order_by(model.TrackNo).all())
            moved = []
            with db.registry.disabled():
                for i, row in enumerate(rows, 1):
                    if row.TrackNo != i:
                        row.TrackNo = i
                        row.updated_at = now
                        moved.append(row)
            if moved:
                db.registry.on_move(moved)

    def delete_tracks(self, db: Any, ids: Iterable[str]) -> list[str]:
        """Supprime des morceaux de la collection (+ cues, playlists, tags...).

        Renvoie la liste des fichiers à mettre à la corbeille APRÈS le commit (ceux qui
        ne sont plus référencés par aucun morceau restant)."""
        from pyrekordbox.masterdb import models as m

        ids = [str(i) for i in ids]
        id_set = set(ids)
        touched_playlists: list[str] = []
        for model in self._content_models():
            for row in db.query(model).filter(model.ContentID.in_(ids)).all():
                if model is m.DjmdSongPlaylist:
                    touched_playlists.append(row.PlaylistID)
                db.delete(row)
        files = []
        for cid in ids:
            cont = db.get_content(ID=cid)
            if cont is None:
                continue
            files.append(native_path(cont.FolderPath))
            db.delete(cont)
        db.flush()
        self._renumber(db, m.DjmdSongPlaylist, "PlaylistID", touched_playlists)
        remaining = [t["path"] for t in self._tracks if t["id"] not in id_set]
        rem_norm = {os.path.normcase(os.path.normpath(p)) for p in remaining if p}
        return [f for f in dict.fromkeys(files)
                if f and os.path.normcase(os.path.normpath(f)) not in rem_norm]

    def merge_into(self, db: Any, keeper_id: str, other_ids: Iterable[str], copy_cues: bool = True) -> None:
        """Fusionne des doublons dans `keeper_id` : playlists, historique, My Tags,
        compteur de lectures, note, couleur, commentaire et (si le gardé n'en a pas) cues."""
        from pyrekordbox.masterdb import models as m

        keeper = db.get_content(ID=str(keeper_id))
        others = [db.get_content(ID=str(o)) for o in other_ids if str(o) != str(keeper_id)]
        others = [o for o in others if o is not None]
        now = dt.datetime.now()

        # Playlists : le gardé remplace le doublon à la même position.
        keeper_pls = {r.PlaylistID for r in db.query(m.DjmdSongPlaylist).filter_by(ContentID=keeper.ID)}
        touched = []
        for o in others:
            for row in db.query(m.DjmdSongPlaylist).filter_by(ContentID=o.ID).all():
                if row.PlaylistID in keeper_pls:
                    touched.append(row.PlaylistID)
                    db.delete(row)
                else:
                    row.ContentID = keeper.ID
                    row.updated_at = now
                    keeper_pls.add(row.PlaylistID)
            # Historique et listes (on garde la trace des lectures).
            for model in (m.DjmdSongHistory, m.DjmdSongTagList, m.DjmdSongHotCueBanklist):
                for row in db.query(model).filter_by(ContentID=o.ID).all():
                    row.ContentID = keeper.ID
            keeper_tags = {r.MyTagID for r in db.query(m.DjmdSongMyTag).filter_by(ContentID=keeper.ID)}
            for row in db.query(m.DjmdSongMyTag).filter_by(ContentID=o.ID).all():
                if row.MyTagID in keeper_tags:
                    db.delete(row)
                else:
                    row.ContentID = keeper.ID
                    keeper_tags.add(row.MyTagID)
        db.flush()
        self._renumber(db, m.DjmdSongPlaylist, "PlaylistID", touched)

        # Métadonnées
        keeper.DJPlayCount = str(_int(keeper.DJPlayCount) + sum(_int(o.DJPlayCount) for o in others))
        keeper.Rating = max([_int(keeper.Rating)] + [_int(o.Rating) for o in others])
        for o in others:
            if not keeper.ColorID and o.ColorID:
                keeper.ColorID = o.ColorID
            if not keeper.Commnt and o.Commnt:
                keeper.Commnt = o.Commnt
            for field in ("GenreID", "LabelID", "AlbumID", "KeyID", "ReleaseYear", "ImagePath"):
                if not getattr(keeper, field) and getattr(o, field):
                    setattr(keeper, field, getattr(o, field))

        # Cues : seulement si le gardé n'en a aucun, depuis le doublon qui en a le plus.
        if copy_cues and db.query(m.DjmdCue).filter_by(ContentID=keeper.ID).count() == 0:
            best = max(others, key=lambda o: db.query(m.DjmdCue).filter_by(ContentID=o.ID).count(), default=None)
            if best is not None:
                for cue in db.query(m.DjmdCue).filter_by(ContentID=best.ID).all():
                    data = {c.name: getattr(cue, c.name) for c in m.DjmdCue.__table__.columns}
                    data.update(ID=str(db.generate_unused_id(m.DjmdCue)), UUID=str(uuid.uuid4()),
                                ContentID=keeper.ID, ContentUUID=keeper.UUID,
                                created_at=now, updated_at=now)
                    for k in ("usn", "rb_local_usn", "rb_data_status", "rb_local_data_status",
                              "rb_local_deleted", "rb_local_synced"):
                        data.pop(k, None)
                    db.add(m.DjmdCue(**data))
                for cc in db.query(m.ContentCue).filter_by(ContentID=best.ID).all():
                    if db.query(m.ContentCue).filter_by(ContentID=keeper.ID).count() == 0:
                        db.add(m.ContentCue(ID=str(db.generate_unused_id(m.ContentCue)), ContentID=keeper.ID,
                                            Cues=(cc.Cues or "").replace(str(best.ID), str(keeper.ID)),
                                            rb_cue_count=cc.rb_cue_count, created_at=now, updated_at=now))
                keeper.CueUpdated = str(_int(keeper.CueUpdated) + 1)
        keeper.updated_at = now

    def set_content_path(self, db: Any, cid: str, path: str | Path) -> None:
        """Change le chemin d'un morceau (base + fichiers d'analyse ANLZ quand ils existent)."""
        try:
            db.update_content_path(str(cid), path, save=True, check_path=True, commit=False)
        except (FileNotFoundError, NotADirectoryError):
            # Pas de fichiers d'analyse lisibles : on ne met à jour que la base.
            cont = db.get_content(ID=str(cid))
            new = str(path).replace("\\", "/")
            old = cont.FolderPath
            cont.FolderPath = new
            if cont.OrgFolderPath and cont.OrgFolderPath.replace("\\", "/") == (old or "").replace("\\", "/"):
                cont.OrgFolderPath = new
            cont.FileNameL = new.rsplit("/", 1)[-1]

    def get_or_create_folder(self, db: Any, name: str = FOLDER_NAME) -> Any:
        from pyrekordbox.masterdb import models as m

        q = db.query(m.DjmdPlaylist).filter_by(Name=name, Attribute=1, ParentID="root").first()
        return q or db.create_playlist_folder(name)

    def create_playlist_with(self, db: Any, name: str, ids: Iterable[str], replace: bool = True) -> Any:
        """Crée (ou remplace) une playlist dans le dossier « RBTools »."""
        from pyrekordbox.masterdb import models as m

        folder = self.get_or_create_folder(db)
        db.flush()
        existing = db.query(m.DjmdPlaylist).filter_by(Name=name, ParentID=folder.ID, Attribute=0).first()
        if existing is not None and replace:
            db.delete_playlist(existing)
            db.flush()
            existing = None
        pl = existing or db.create_playlist(name, parent=folder)
        db.flush()
        present = {r.ContentID for r in db.query(m.DjmdSongPlaylist).filter_by(PlaylistID=pl.ID)}
        for cid in dict.fromkeys(str(i) for i in ids):
            if cid not in present:
                db.add_to_playlist(pl, cid)
                db.flush()
        return pl

    def trash_files(self, files: Iterable[str], job: Any = None, batch: int = 25) -> dict:
        """Envoie des fichiers à la corbeille par paquets (bien plus rapide sous Windows),
        avec progression si `job` est fourni."""
        from send2trash import send2trash

        files = [f for f in dict.fromkeys(files) if f]
        trashed, errors, freed = [], [], 0
        if job is not None:
            job.progress(0, len(files), "Envoi à la corbeille…")
        for i in range(0, len(files), batch):
            chunk = [f for f in files[i:i + batch] if os.path.exists(f)]
            sizes = {f: os.path.getsize(f) for f in chunk}
            try:
                if chunk:
                    send2trash(chunk)
                trashed += chunk
                freed += sum(sizes.values())
            except Exception:
                for f in chunk:  # un fichier pose problème : on refait un par un
                    try:
                        if to_trash(f):
                            trashed.append(f)
                            freed += sizes[f]
                    except Exception as exc:
                        errors.append(f"{os.path.basename(f)} : {exc}")
            if job is not None:
                done = min(i + batch, len(files))
                job.progress(done, None, f"{done} / {len(files)} fichiers envoyés à la corbeille")
        return {"trashed": trashed, "errors": errors, "freed": freed}

    def used_paths(self, exclude: Iterable[str] = ()) -> set[str]:
        """Chemins (normalisés) utilisés par les morceaux de la collection."""
        ex = set(exclude)
        return {os.path.normcase(os.path.normpath(t["path"])) for t in self._tracks if t["path"] and t["id"] not in ex}

    def remove_and_trash(self, ids: Iterable[str], reason: str, trash: bool = True) -> dict:
        ids = list(ids)
        with self.writing(reason) as db:
            files = self.delete_tracks(db, ids)
        res = self.trash_files(files) if trash else {"trashed": [], "errors": [], "freed": 0}
        res["removed"] = len(ids)
        return res

    def path_in_use(self, path: str, exclude: Iterable[str] = ()) -> bool:
        return os.path.normcase(os.path.normpath(path)) in self.used_paths(exclude)
