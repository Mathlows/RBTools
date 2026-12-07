"""Serveur local (127.0.0.1 uniquement) : API JSON + interface web."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .core.fileops import AUDIO_EXTS
from .core.jobs import JobManager
from .core.library import Library, RekordboxRunningError
from .core.settings import Settings
from .tools import analysis, convert, duplicates, files, insights, playlists, quality, smash, tags

WEB = Path(__file__).parent / "web"


def create_app(lib: Library | None = None, **lib_kwargs: Any) -> FastAPI:
    app = FastAPI(title="RB Tools", docs_url=None, redoc_url=None)
    lib = lib or Library(settings=Settings(), **lib_kwargs)
    jobs = JobManager()
    app.state.lib = lib

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # Protection : seul l'onglet RB Tools peut modifier quoi que ce soit.
        host = (request.headers.get("host") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost", "testserver"):
            return JSONResponse({"error": "Hôte refusé"}, status_code=403)
        if request.method != "GET" and request.headers.get("x-rbtools") != "1":
            return JSONResponse({"error": "Requête refusée"}, status_code=403)
        try:
            return await call_next(request)
        except RekordboxRunningError as exc:
            return JSONResponse({"error": str(exc), "rekordbox_running": True}, status_code=409)
        except Exception as exc:  # message lisible dans l'interface
            import traceback

            traceback.print_exc()
            return JSONResponse({"error": f"{type(exc).__name__}: {exc}"}, status_code=400)

    def need_lib() -> Library:
        if not lib.ok:
            raise RuntimeError(lib.error or "Base Rekordbox introuvable : vérifie le chemin dans Réglages.")
        return lib

    def job_response(name: str, fn) -> dict:
        return jobs.start(name, fn).to_dict()

    # ------------------------------------------------------------ général
    @app.get("/api/status")
    def status() -> dict:
        return {**lib.status(), "settings": lib.settings.data}

    @app.post("/api/reload")
    def reload() -> dict:
        lib.open()
        return lib.status()

    @app.post("/api/settings")
    def save_settings(values: dict = Body(...)) -> dict:
        old_db = lib.settings["db_path"]
        lib.settings.update(values)
        lib.backups.keep = int(lib.settings["backup_keep"] or 3)
        if values.get("db_path", old_db) != old_db:
            lib._explicit_path = None
            lib.open()
        return {**lib.status(), "settings": lib.settings.data}

    @app.post("/api/backups/create")
    def backup_now() -> dict:
        need_lib().backups.create(lib.db_path, "Sauvegarde manuelle")
        return lib.status()

    @app.post("/api/backups/restore")
    def backup_restore(body: dict = Body(...)) -> dict:
        need_lib().restore_backup(body["name"])
        return lib.status()

    @app.get("/api/jobs/{jid}")
    def job(jid: str) -> dict:
        j = jobs.get(jid)
        return j.to_dict() if j else {"status": "unknown"}

    @app.post("/api/jobs/{jid}/cancel")
    def job_cancel(jid: str) -> dict:
        j = jobs.get(jid)
        if j:
            j.cancelled = True
        return {"ok": True}

    @app.get("/api/playlists")
    def get_playlists() -> list:
        return need_lib().playlists()

    @app.get("/api/audio/{cid}")
    def audio(cid: str):
        t = need_lib().track(cid)
        if not t or not t["exists"]:
            return Response(status_code=404)
        return FileResponse(t["path"])

    @app.get("/api/artwork/{cid}")
    def artwork(cid: str):
        p = need_lib().artwork_path(cid)
        return FileResponse(p) if p else Response(status_code=404)

    @app.post("/api/tracks/remove")
    def remove_tracks(body: dict = Body(...)) -> dict:
        return need_lib().remove_and_trash(body["ids"], body.get("reason") or "Suppression de morceaux",
                                           trash=body.get("trash", True))

    @app.post("/api/playlists/save")
    def save_playlist(body: dict = Body(...)) -> dict:
        return playlists.save_playlist(need_lib(), body["name"], body["ids"])

    # ------------------------------------------------------------ doublons
    @app.get("/api/duplicates")
    def dups(tolerance: int = 3) -> list:
        return duplicates.find_duplicates(need_lib(), tolerance)

    @app.post("/api/duplicates/resolve")
    def dups_resolve(body: dict = Body(...)) -> dict:
        return duplicates.resolve(need_lib(), body["decisions"], merge=body.get("merge", True),
                                  trash=body.get("trash", True))

    # ------------------------------------------------------------ smash or pass
    @app.get("/api/smash/sources")
    def smash_sources() -> list:
        return smash.sources(need_lib())

    @app.get("/api/smash/state")
    def smash_state() -> dict:
        return smash.state(need_lib())

    @app.post("/api/smash/start")
    def smash_start(body: dict = Body(...)) -> dict:
        return smash.start(need_lib(), body.get("source", "all"), body.get("shuffle", True))

    @app.post("/api/smash/decide")
    def smash_decide(body: dict = Body(...)) -> dict:
        return smash.decide(need_lib(), body["verdict"])

    @app.post("/api/smash/undo")
    def smash_undo() -> dict:
        return smash.undo(need_lib())

    @app.get("/api/smash/results")
    def smash_results() -> dict:
        return smash.results(need_lib())

    @app.post("/api/smash/finish")
    def smash_finish(body: dict = Body(...)) -> dict:
        return smash.finish(need_lib(), body.get("make_playlists", True), body.get("trash_pass", False))

    @app.post("/api/smash/reset")
    def smash_reset() -> dict:
        smash.reset()
        return {"active": False}

    # ------------------------------------------------------------ conversion
    @app.get("/api/convert/candidates")
    def conv_candidates() -> list:
        return convert.candidates(need_lib())

    @app.post("/api/convert")
    def conv(body: dict = Body(...)) -> dict:
        need_lib()
        return job_response("Conversion MP3", lambda j: convert.convert(lib, body["ids"], j, body.get("trash_original")))

    # ------------------------------------------------------------ fichiers
    @app.post("/api/missing/scan")
    def missing_scan() -> dict:
        need_lib()
        return job_response("Fichiers manquants", lambda j: files.find_missing(lib, True, j))

    @app.post("/api/missing/relink")
    def missing_relink(body: dict = Body(...)) -> dict:
        return files.relink(need_lib(), body["pairs"])

    @app.post("/api/orphans/scan")
    def orphans_scan() -> dict:
        need_lib()
        return job_response("Fichiers orphelins", lambda j: files.find_orphans(lib, j))

    def _check_orphans(paths: list[str]) -> list[str]:
        """Sécurité : uniquement des fichiers audio, dans les dossiers de musique, hors collection."""
        roots = [os.path.normcase(os.path.abspath(r)).rstrip(os.sep) + os.sep for r in lib.settings["music_folders"] if r]
        used = lib.used_paths()
        ok = []
        for p in paths:
            ap = os.path.normcase(os.path.abspath(p))
            if (any(ap.startswith(r) for r in roots) and os.path.splitext(ap)[1] in AUDIO_EXTS
                    and os.path.normcase(os.path.normpath(p)) not in used):
                ok.append(p)
        return ok

    @app.post("/api/orphans/trash")
    def orphans_trash(body: dict = Body(...)) -> dict:
        need_lib()
        paths = _check_orphans(body["paths"])
        return job_response("Suppression des fichiers orphelins", lambda j: lib.trash_files(paths, j))

    @app.post("/api/orphans/import")
    def orphans_import(body: dict = Body(...)) -> dict:
        need_lib()
        paths = _check_orphans(body["paths"])
        return job_response("Import des fichiers orphelins", lambda j: files.import_files(lib, paths, job=j))

    # ------------------------------------------------------------ qualité / analyse
    @app.get("/api/quality/low")
    def q_low() -> list:
        return quality.low_bitrate(need_lib())

    @app.post("/api/quality/scan")
    def q_scan(body: dict = Body(default={})) -> dict:
        need_lib()
        return job_response("Détection faux 320", lambda j: quality.scan(lib, j, body.get("ids")))

    @app.get("/api/analysis")
    def an() -> list:
        return analysis.find_issues(need_lib())

    # ------------------------------------------------------------ tags / renommage
    @app.get("/api/tags/suggest")
    def tags_suggest(remove_original: bool = False) -> list:
        return tags.suggest(need_lib(), remove_original)

    @app.post("/api/tags/apply")
    def tags_apply(body: dict = Body(...)) -> dict:
        return tags.apply(need_lib(), body["changes"], body.get("write_files", False))

    @app.get("/api/tags/artwork")
    def tags_artwork() -> list:
        return tags.missing_artwork(need_lib())

    @app.post("/api/rename/preview")
    def rename_preview(body: dict = Body(...)) -> list:
        return tags.preview_rename(need_lib(), body.get("pattern") or "{artist} - {title}",
                                   body.get("folder_pattern", ""), body.get("root", ""), body.get("ids"))

    @app.post("/api/rename/apply")
    def rename_apply(body: dict = Body(...)) -> dict:
        return tags.apply_rename(need_lib(), body["moves"])

    # ------------------------------------------------------------ playlists
    @app.get("/api/hygiene")
    def hygiene() -> list:
        return playlists.preview(need_lib())

    @app.post("/api/hygiene/generate")
    def hygiene_gen(body: dict = Body(...)) -> dict:
        return playlists.generate(need_lib(), body["rules"])

    @app.get("/api/playlists/problems")
    def pl_problems() -> dict:
        return playlists.find_problems(need_lib())

    @app.post("/api/playlists/fix")
    def pl_fix(body: dict = Body(...)) -> dict:
        return playlists.fix(need_lib(), body.get("delete", []), body.get("dedupe", []))

    # ------------------------------------------------------------ insights
    @app.get("/api/stats")
    def st() -> dict:
        return insights.stats(need_lib())

    @app.post("/api/usb")
    def usb(body: dict = Body(...)) -> dict:
        return insights.compare_usb(need_lib(), body["path"], body.get("playlist_id") or None)

    @app.post("/api/wishlist")
    def wish(body: dict = Body(...)) -> list:
        return insights.match_wishlist(need_lib(), body["text"])

    # ------------------------------------------------------------ interface
    @app.get("/")
    def index():
        return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-store"})

    app.mount("/static", StaticFiles(directory=WEB), name="static")
    return app
