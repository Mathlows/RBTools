"""Lance RB Tools : `python -m rbtools` (ouvre le navigateur sur http://127.0.0.1:8765)."""
from __future__ import annotations

import argparse
import socket
import threading
import webbrowser


def free_port(preferred: int) -> int:
    for port in (preferred, 0):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    return preferred


def main() -> None:
    ap = argparse.ArgumentParser(prog="rbtools", description="RB Tools — rangement de bibliothèque Rekordbox")
    ap.add_argument("--db", help="Chemin de master.db (sinon détection automatique)")
    ap.add_argument("--no-unlock", action="store_true", help="Base non chiffrée (tests)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    import uvicorn

    from .server import create_app

    app = create_app(db_path=args.db, unlock=not args.no_unlock)
    port = free_port(args.port)
    url = f"http://127.0.0.1:{port}"
    print(f"RB Tools : {url}  (Ctrl+C pour quitter)")
    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
