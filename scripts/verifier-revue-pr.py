#!/usr/bin/env python3
"""Hook PreToolUse (Bash) : refuse `gh pr create` vers un dépôt qui a un `analyse.toml` (dépôt
Rust du jeu) tant que la description de la PR n'a pas de section « Revue d'analyse » : la revue
de la branche (skill revue-avant-pr, `analyse revue <dépôt>`) se fait avant chaque PR.

Entrée : le JSON du hook sur l'entrée standard. Sortie : code 0 (laisser passer) ou 2 (refuser,
raison sur la sortie d'erreur, rendue à Claude).
"""

import json
import os
import re
import shlex
import subprocess
import sys

TITRE = re.compile(r"revue d['’]analyse", re.IGNORECASE)


def racine_git(chemin):
    try:
        r = subprocess.run(["git", "-C", chemin, "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def main():
    try:
        entree = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    commande = (entree.get("tool_input") or {}).get("command") or ""
    if "gh pr create" not in commande:
        return 0
    cwd = entree.get("cwd") or os.getcwd()
    # Dossiers où la commande s'exécute : le dossier courant et chaque `cd X` ou `git -C X`.
    candidats = [cwd]
    for m in re.finditer(r"(?:\bcd|\s-C)\s+((?:\"[^\"]+\")|(?:'[^']+')|[^\s;&|)]+)", commande):
        try:
            p = shlex.split(m.group(1))[0]
        except ValueError:
            continue
        p = os.path.expanduser(p)
        candidats.append(p if os.path.isabs(p) else os.path.join(cwd, p))
    # Dépôt nommé par -R / --repo labatailledefrance/<dépôt> : son clone, à côté des autres.
    for m in re.finditer(r"(?:-R|--repo)\s+labatailledefrance/([A-Za-z0-9._-]+)", commande):
        candidats.append(os.path.join(os.environ.get("CLAUDE_PROJECT_DIR", cwd), m.group(1)))
    depots = {r for r in (racine_git(c) for c in candidats if os.path.isdir(c)) if r}
    concernes = sorted(d for d in depots if os.path.exists(os.path.join(d, "analyse.toml")))
    if not concernes:
        return 0
    # La description : un fichier (--body-file), sinon le texte de la commande (heredoc, --body).
    corps = commande
    m = re.search(r"--body-file\s+((?:\"[^\"]+\")|(?:'[^']+')|\S+)", commande)
    if m:
        try:
            f = shlex.split(m.group(1))[0]
            f = f if os.path.isabs(f) else os.path.join(cwd, f)
            with open(f, encoding="utf-8") as fic:
                corps = fic.read()
        except (OSError, ValueError):
            pass
    if TITRE.search(corps):
        return 0
    noms = ", ".join(os.path.basename(d) for d in concernes)
    print(
        f"PR refusée : {noms} a des règles d'architecture (analyse.toml) et la description n'a pas de "
        "section « Revue d'analyse ». Avant chaque PR d'un dépôt Rust : skill revue-avant-pr "
        "(`analyse revue <dépôt>`), se remettre en question sur l'implémentation, corriger, puis "
        "résumer la revue dans la description (section « ## Revue d'analyse »).",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
