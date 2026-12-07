#!/bin/bash
# Double-clique sur ce fichier pour lancer RB Tools (macOS).
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 est introuvable. Installe-le depuis https://www.python.org/downloads/"
  read -r -p "Appuie sur Entrée pour fermer"
  exit 1
fi
if [ ! -x .venv/bin/python ]; then
  echo "Première installation, patiente une minute..."
  python3 -m venv .venv && .venv/bin/python -m pip install --upgrade pip >/dev/null \
    && .venv/bin/python -m pip install -e . || { echo "L'installation a échoué."; read -r; exit 1; }
fi
exec .venv/bin/python -m rbtools
