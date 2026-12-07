from fastapi.testclient import TestClient

from tests.test_tools import env  # noqa: F401  (fixture)


def client(lib):
    from rbtools.server import create_app

    return TestClient(create_app(lib=lib))


def test_api_guard_and_flow(env):  # noqa: F811
    c = client(env)
    assert c.get("/api/status").json()["ok"]
    # POST sans l'en-tête X-RBTools : refusé (protection CSRF)
    assert c.post("/api/reload").status_code == 403
    # Hôte étranger (DNS rebinding) : refusé
    assert c.get("/api/status", headers={"host": "evil.com"}).status_code == 403
    H = {"X-RBTools": "1"}
    groups = c.get("/api/duplicates").json()
    assert groups
    g = groups[0]
    rm = [m["id"] for m in g["members"] if not m["keep"]]
    r = c.post("/api/duplicates/resolve", json={"decisions": [{"keeper": g["keeper"], "remove": rm}]}, headers=H)
    assert r.status_code == 200 and r.json()["removed"] == len(rm)
    assert c.get("/").status_code == 200
    assert c.get("/static/app.js").status_code == 200
    t = next(t for t in env.tracks() if t["exists"])
    assert c.get(f"/api/audio/{t['id']}").status_code == 200
    # Orphelins : refuse un chemin hors des dossiers de musique
    import time

    def wait(job):
        for _ in range(100):
            j = c.get(f"/api/jobs/{job['id']}").json()
            if j["status"] != "running":
                return j
            time.sleep(0.1)

    assert wait(c.post("/api/orphans/trash", json={"paths": ["/etc/passwd"]}, headers=H).json())["result"]["trashed"] == []
    # Vrais orphelins : envoyés à la corbeille par paquets, avec progression
    from rbtools.tools import files

    orphans = [o["path"] for o in files.find_orphans(env)]
    j = wait(c.post("/api/orphans/trash", json={"paths": orphans}, headers=H).json())
    assert j["status"] == "done" and len(j["result"]["trashed"]) == len(orphans) and j["done"] == len(orphans)
    import os

    assert not any(os.path.exists(p) for p in orphans)


def test_api_rekordbox_running(env, monkeypatch):  # noqa: F811
    monkeypatch.delenv("RBTOOLS_IGNORE_RUNNING")
    import rbtools.core.library as L

    monkeypatch.setattr(L, "rekordbox_running", lambda: True)
    c = client(env)
    r = c.post("/api/tracks/remove", json={"ids": [env.tracks()[0]["id"]]}, headers={"X-RBTools": "1"})
    assert r.status_code == 409 and r.json()["rekordbox_running"]
