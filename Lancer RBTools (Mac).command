#!/bin/bash
# Double-clique sur ce fichier pour lancer RB Tools (macOS).
cd "$(dirname "$0")" || exit 1
# La librairie qui lit la base Rekordbox existe pour Python 3.10 à 3.14.
PY=""
for v in 3.13 3.14 3.12 3.11 3.10; do
  if command -v "python$v" >/dev/null 2>&1; then PY="python$v"; break; fi
done
if [ -z "$PY" ] && command -v python3 >/dev/null 2>&1 \
   && python3 -c 'import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,14) else 1)'; then
  PY=python3
fi
if [ ! -f .venv/installed.ok ]; then
  if [ -z "$PY" ]; then
    echo "Aucun Python compatible : RB Tools a besoin de Python 3.10 à 3.14."
    echo "Installe Python 3.13 : https://www.python.org/downloads/ (choisis une version 3.13.x)"
    read -r -p "Appuie sur Entrée pour fermer"
    exit 1
  fi
  echo "Première installation avec $PY, patiente une à deux minutes..."
  rm -rf .venv
  "$PY" -m venv .venv && .venv/bin/python -m pip install --upgrade pip \
    && .venv/bin/python -m pip install -e . && touch .venv/installed.ok \
    || { echo "L'installation a échoué. Copie le message ci-dessus et envoie-le."; read -r; exit 1; }
fi
.venv/bin/python -m rbtools || { echo "RB Tools s'est arrêté avec une erreur. Copie le message ci-dessus."; read -r; }
