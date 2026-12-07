import os
import shutil
from pathlib import Path

import pytest

from tests.fixtures import build_library

_CACHE = Path(__file__).parent / ".cache_lib"


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("RBTOOLS_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))  # corbeille Linux
    monkeypatch.setenv("RBTOOLS_IGNORE_RUNNING", "1")
    # La génération audio prend quelques secondes : on la fait une fois puis on copie.
    if not _CACHE.exists():
        build_library(_CACHE)
    shutil.copytree(_CACHE, tmp_path / "lib")
    # Les chemins de la base pointent vers _CACHE : on les réécrit vers la copie.
    import sqlite3

    con = sqlite3.connect(tmp_path / "lib" / "db" / "master.db")
    con.execute("UPDATE djmdContent SET FolderPath = REPLACE(FolderPath, ?, ?)",
                (str(_CACHE).replace("\\", "/"), str(tmp_path / "lib").replace("\\", "/")))
    con.commit()
    con.close()
    from rbtools.core.library import Library
    from rbtools.core.settings import Settings

    s = Settings()
    s.update({"music_folders": [str(tmp_path / "lib" / "music")]})
    lib = Library(settings=s, db_path=str(tmp_path / "lib" / "db" / "master.db"), unlock=False)
    assert lib.ok, lib.error
    lib.root = tmp_path / "lib"
    return lib


def by_title(lib, title, ext=None):
    return [t for t in lib.tracks() if t["title"] == title and (ext is None or t["ext"] == ext)]


def test_duplicates_and_merge(env):
    from rbtools.tools import duplicates

    groups = duplicates.find_duplicates(env)
    song = next(g for g in groups if "song one" in g["key"])
    assert len(song["members"]) == 3
    keeper = env.track(song["keeper"])
    assert keeper["plays"] == 5 and keeper["hotcues"] == 3
    # Extended Mix / Radio Edit ne sont PAS des doublons
    assert not any("track two" in g["key"] for g in groups)

    # On met le WAV dans une playlist pour vérifier la fusion
    wav = next(m for m in song["members"] if m["ext"] == ".wav")
    with env.writing("test") as db:
        env.create_playlist_with(db, "Test PL", [wav["id"]])
    remove = [m["id"] for m in song["members"] if not m["keep"]]
    files = [env.track(i)["path"] for i in remove]
    res = duplicates.resolve(env, [{"keeper": keeper["id"], "remove": remove}])
    assert res["removed"] == 2 and len(res["trashed"]) == 2
    assert all(not os.path.exists(f) for f in files)
    k = env.track(keeper["id"])
    assert "Test PL" in k["playlists"] and "Warmup" in k["playlists"]
    assert len(by_title(env, "Song One")) == 1
    assert len(env.backups.list()) >= 1


def test_merge_copies_cues(env):
    from rbtools.tools import duplicates

    song = next(g for g in duplicates.find_duplicates(env) if "song one" in g["key"])
    rich = song["keeper"]
    poor = next(m["id"] for m in song["members"] if m["ext"] == ".wav")
    duplicates.resolve(env, [{"keeper": poor, "remove": [rich]}])
    t = env.track(poor)
    assert t["hotcues"] == 3 and t["plays"] == 5 and "Warmup" in t["playlists"]


def test_missing_and_relink(env):
    from rbtools.tools import files

    missing = [m for m in files.find_missing(env) if m["title"] == "Gone"]
    assert missing and missing[0]["candidates"]
    res = files.relink(env, [{"id": missing[0]["id"], "path": missing[0]["candidates"][0]["path"]}])
    assert res["relinked"] == 1
    assert env.track(missing[0]["id"])["exists"]


def test_orphans_and_import(env):
    from rbtools.tools import files

    orphans = files.find_orphans(env)
    names = [o["filename"] for o in orphans]
    assert "Orphan - Never Imported.mp3" in names
    p = next(o["path"] for o in orphans if o["filename"] == "Orphan - Never Imported.mp3")
    assert files.import_files(env, [p])["added"] == 1
    t = next(t for t in env.tracks() if t["title"] == "Never Imported")
    assert t["artist"] == "Orphan" and "Importés" in t["playlists"]


def test_quality(env):
    from rbtools.core.jobs import Job
    from rbtools.tools import quality

    assert [t["title"] for t in quality.low_bitrate(env)] == ["Quality"]
    res = quality.scan(env, Job("q"))
    flagged = {r["title"]: r for r in res}
    assert "Three Twenty" in flagged, res
    assert "Track" not in flagged  # vrai 320


def test_analysis(env):
    from rbtools.tools import analysis

    issues = {t["title"]: t["issues"] for t in analysis.find_issues(env)}
    assert any("Pas de BPM" in i for i in issues["Track"])
    assert any("BPM suspect" in i for i in issues["Time"])


def test_convert(env):
    from rbtools.core.jobs import Job
    from rbtools.tools import convert

    wav = next(t for t in convert.candidates(env) if t["ext"] == ".wav")
    old = wav["path"]
    res = convert.convert(env, [wav["id"]], Job("c"))
    assert res["converted"] == 1, res
    t = env.track(wav["id"])
    assert t["ext"] == ".mp3" and t["filetype"] == "MP3" and t["bitrate"] == 320 and t["exists"]
    assert not os.path.exists(old)
    import mutagen

    f = mutagen.File(t["path"])
    assert f.info.bitrate >= 315_000


def test_tags_and_rename(env):
    from rbtools.tools import tags

    sug = {s["old_title"]: s for s in tags.suggest(env)}
    assert sug["hello world"]["title"] == "Hello World"
    assert sug["hello world"]["artist"] == "Artist C feat. Someone"
    assert sug[""]["title"] == "Untagged File"
    tags.apply(env, [sug["hello world"]], write_files=True)
    t = next(t for t in env.tracks() if t["title"] == "Hello World")
    assert t["artist"] == "Artist C feat. Someone"

    moves = tags.preview_rename(env, "{title} ({artist})", folder_pattern="{genre}/{bpm}",
                                root=str(env.root / "sorted"), ids=[t["id"]])
    assert moves and moves[0]["new"].endswith(os.path.join("Inconnu", "120", "Hello World (Artist C feat. Someone).mp3"))
    old = t["path"]
    tags.apply_rename(env, moves)
    t2 = env.track(t["id"])
    assert t2["exists"] and t2["path"] == moves[0]["new"] and not os.path.exists(old)


def test_playlists(env):
    from rbtools.tools import playlists

    prev = {p["rule"]: p["count"] for p in playlists.preview(env)}
    assert prev["never_played"] > 0
    playlists.generate(env, ["never_played", "no_cues"])
    names = [p["name"] for p in env.playlists()]
    assert "RBTools" in names and "Jamais joués" in names
    probs = playlists.find_problems(env)
    assert any(p["name"] == "Empty one" for p in probs["empty"])
    playlists.fix(env, [p["id"] for p in probs["empty"]], [])
    assert "Empty one" not in [p["name"] for p in env.playlists()]


def test_insights(env, tmp_path):
    from rbtools.tools import insights

    st = insights.stats(env)
    assert st["count"] == len(env.tracks())
    m = insights.match_wishlist(env, "Artist A - Song One\nArtist B - Track Two (Extended Mix)\nNobody - Nothing")
    assert [x["found"] for x in m] == [True, True, False]
    csv_text = "Track Name,Artist Name(s)\nSong One,Artist A\n"
    assert insights.match_wishlist(env, csv_text)[0]["found"]
    usb = tmp_path / "usb" / "Contents" / "Artist A"
    usb.mkdir(parents=True)
    shutil.copy(next(t["path"] for t in env.tracks() if t["filename"] == "Artist A - Song One.mp3"), usb)
    (usb / "Not In Library.mp3").write_bytes(b"x")
    r = insights.compare_usb(env, str(tmp_path / "usb"))
    assert r["usb_count"] == 2 and [x["filename"] for x in r["only_usb"]] == ["Not In Library.mp3"]


def test_smash(env):
    from rbtools.tools import smash

    before = len(env.tracks())
    st = smash.start(env, "all", shuffle=False)
    total = st["total"]
    assert total > 3
    smash.decide(env, "smash")
    smash.decide(env, "pass")
    st = smash.undo(env)
    assert st["pass"] == 0 and st["index"] == 1
    smash.decide(env, "pass")
    res = smash.finish(env, make_playlists=True, trash_pass=True)
    assert res["smash"] == 1 and res["pass"] == 1 and res["removed"] == 1
    assert len(env.tracks()) == before - 1


def test_backup_restore(env):
    n = len(env.tracks())
    env.remove_and_trash([env.tracks()[0]["id"]], "test")
    assert len(env.tracks()) == n - 1
    first = env.backups.list()[0]["name"]
    env.restore_backup(first)
    assert len(env.tracks()) == n
