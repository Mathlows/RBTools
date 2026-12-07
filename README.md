# RB Tools

Un petit outil pour ranger sa bibliothèque **Rekordbox 6 et 7** et récupérer de la place.
Il tourne en local sur ton ordinateur (Windows ou macOS) et s'ouvre dans ton navigateur.

## Les outils

| | Outil | Ce qu'il fait |
|---|---|---|
| 🧹 | **Doublons** | Détecte les doublons (même artiste + titre, durée proche). Remonte d'abord ceux qui n'ont jamais été joués, n'ont pas de cue et ne sont dans aucune playlist. **Fusion** : la version gardée récupère playlists, historique, compteur de lectures, My Tags, note, couleur et cues (si elle n'en a pas). Bouton pour tout supprimer (corbeille). |
| ❤️ | **SMASH or PASS** | Trie tes morceaux un par un en les écoutant : `→` garder, `←` jeter, `↑` annuler, `↓` passer, `Espace` pause, `Maj+←/→` ±15 s, `1`…`9` pour aller de 10 à 90 % du morceau. On peut aussi glisser la carte à la souris. La session est sauvegardée. À la fin : playlists SMASH / PASS, ou suppression directe des PASS. |
| 🎚️ | **Conversion MP3** | WAV / FLAC / AIFF → MP3 320 kbps CBR (LAME, ID3v2.3, pochette conservée). Le morceau garde cues, playlists et historique : seul le fichier change. L'original part à la corbeille. |
| 🗂️ | **Fichiers orphelins** | Fichiers audio présents dans tes dossiers mais jamais importés : à supprimer ou importer. |
| ❗ | **Fichiers manquants** | Les morceaux avec le « ! » rouge : RB Tools retrouve le fichier dans tes dossiers et le reconnecte, ou retire le morceau de la collection. |
| 🔍 | **Qualité audio** | Fichiers sous 320 kbps + **détecteur de faux 320 / faux lossless** (analyse du spectre). |
| 📈 | **Analyse / BPM** | Morceaux non analysés, sans BPM ou sans tonalité, BPM probablement doublé ou divisé par deux → playlist « À analyser ». |
| 🏷️ | **Nettoyage des tags** | `ft.` / `Feat` → `feat.`, MAJUSCULES → Casse Normale, titres vides remplis depuis le nom du fichier, pochettes manquantes. Chaque proposition se corrige avant d'être appliquée. |
| 📁 | **Renommer / ranger** | Renomme les fichiers selon un modèle (`{artist} - {title}`) et les range en dossiers (`{genre}/{year}`), en mettant à jour les chemins dans Rekordbox. |
| 📋 | **Playlists** | Playlists « hygiène » automatiques (jamais joués, pas joués depuis 1 an, sans cue, ajoutés ce mois-ci...) et nettoyage (playlists vides, morceaux en double dans une playlist). |
| 📊 | **Statistiques** | Espace par format, BPM, tonalités, genres, artistes, les plus joués. |
| 💾 | **Clé USB** | Compare une clé exportée avec ta bibliothèque (ce qui manque d'un côté ou de l'autre). |
| 🛒 | **Wishlist** | Colle une liste « Artiste - Titre » ou un CSV Spotify / Beatport : ce que tu as déjà, ce qui te manque. |

## Installation

1. Installe **Python 3.13** (3.10 à 3.14 fonctionnent, **pas 3.15** pour l'instant) :
   <https://www.python.org/downloads/> (choisis une version 3.13.x) (sur Windows, coche « Add python.exe to PATH »).
   Sur Windows, si tu as déjà le gestionnaire Python récent (`py install`), le lanceur installe 3.13 tout seul.
2. Télécharge ce dépôt (bouton vert **Code → Download ZIP**) et dézippe-le.
3. Double-clique sur :
   - Windows : `Lancer RBTools (Windows).bat`
   - Mac : `Lancer RBTools (Mac).command` (la première fois : clic droit → Ouvrir)

La première fois, l'installation prend une minute. Ensuite RB Tools s'ouvre dans le navigateur
(<http://127.0.0.1:8765>). ffmpeg est fourni automatiquement, rien d'autre à installer.

Va ensuite dans **Réglages** pour indiquer tes **dossiers de musique** (utiles pour les fichiers
orphelins et manquants). La base Rekordbox est trouvée automatiquement.

En ligne de commande : `pip install -e .` puis `rbtools` (options : `--db CHEMIN`, `--port`, `--no-browser`).

## Sécurité

- **Ferme Rekordbox** avant toute modification. RB Tools le détecte et refuse d'écrire tant qu'il est ouvert
  (la lecture, elle, fonctionne).
- **Sauvegarde automatique** de la base avant chaque modification, restaurable en un clic depuis l'Accueil.
  Seule la base est copiée (`master.db` + `masterPlaylists6.xml`), **jamais la musique** : une sauvegarde
  pèse la taille de `master.db` (souvent entre 20 et 300 Mo) et seules les 3 dernières sont conservées
  (réglable). Elles sont dans `%APPDATA%\RBTools\backups` (Windows) ou
  `~/Library/Application Support/RBTools/backups` (Mac).
- Les fichiers supprimés vont dans la **corbeille** : rien n'est effacé définitivement tant que tu ne la vides pas.
  C'est la corbeille qui libère réellement la place.
- Si tu utilises **Cloud Library Sync**, laisse Rekordbox se synchroniser après les modifications,
  et évite de modifier la bibliothèque depuis deux ordinateurs en même temps.

## Limites connues

- Conversion WAV → MP3 : selon les morceaux, les cues peuvent être décalés de quelques millisecondes
  (c'est propre au format MP3). Vérifie tes morceaux importants.
- Les morceaux importés par « Fichiers orphelins » doivent être analysés dans Rekordbox
  (ils sont rassemblés dans la playlist `RBTools / Importés`).
- Les morceaux de streaming (Beatport, SoundCloud, Tidal...) et les samples fournis avec Rekordbox sont ignorés.

## Développement

```bash
pip install -e ".[dev]"
pytest
```

Les tests utilisent une vraie base Rekordbox de test (non chiffrée, issue de
[pyrekordbox](https://github.com/dylanljones/pyrekordbox)) et génèrent de vrais fichiers audio.

Lancer l'interface sur une base de test : `python -m rbtools --db tests/.cache_lib/db/master.db --no-unlock`.

Structure :

```
rbtools/
  core/      accès à la base (library.py), sauvegardes, fichiers, tâches de fond
  tools/     un module par outil (duplicates, smash, convert, files, quality, tags, playlists...)
  server.py  API locale (FastAPI, 127.0.0.1 uniquement)
  web/       interface (HTML / CSS / JS sans framework)
```
