#!/usr/bin/env bash
# Pile de branches (une PR chacune, un seul commit à elle, chacune posée sur la précédente).
#
#   .claude/scripts/pile.sh reposer <dépôt> <base> <branche…>   # après la fusion du bas de la pile ; ne pousse rien
#   .claude/scripts/pile.sh pousser <dépôt> <branche…>          # refuse une branche distante qui a bougé
#
# Reposer ne touche pas à l'arbre de travail et signe chaque commit ; la branche courante, si elle est de la pile, doit
# être propre. Un conflit arrête tout, sauf celui de la dette d'analyse : on y garde ce que les deux côtés ont résorbé.
set -euo pipefail
action="${1:-}"
if [ $# -lt 3 ] || { [ "$action" != reposer ] && [ "$action" != pousser ]; }; then
  sed -n '2,8p' "$0"
  exit 2
fi
cd "$(dirname "$0")/../../$2"
shift 2
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

# Dette de la branche $2, sans les entrées que $3 a résorbées depuis $1.
dette() {
  python3 - "$@" <<'PY'
import subprocess, sys
def lignes(revision):
    commande = ["git", "show", f"{revision}:analyse-dette.toml"]
    return subprocess.run(commande, capture_output=True, text=True, check=True).stdout.splitlines(True)
def cle(ligne):
    return ligne.split(" = ")[0] if ligne.startswith('"') else None
parent, branche, dessous = map(lignes, sys.argv[1:4])
resorbees = set(map(cle, parent)) - set(map(cle, dessous)) - {None}
sys.stdout.write("".join(l for l in branche if cle(l) not in resorbees))
PY
}

reposer() {
  local dessous courante branche ancienne parent arbre commit
  dessous="$(git rev-parse "$1")"
  courante="$(git branch --show-current)"
  shift
  for branche in "$@"; do
    ancienne="$(git rev-parse "$branche")"
    parent="$(git rev-parse "$ancienne^")"
    if [ "$parent" = "$dessous" ]; then
      echo "$branche : déjà posée"
      dessous="$ancienne"
      continue
    fi
    if ! arbre="$(git merge-tree --write-tree --name-only --merge-base="$parent" "$ancienne" "$dessous")"; then
      if [ "$(sed -n '2,/^$/p' <<< "$arbre" | sed '/^$/d')" != analyse-dette.toml ]; then
        printf '%s : conflit\n%s\n' "$branche" "$arbre"
        exit 1
      fi
      dette "$parent" "$ancienne" "$dessous" > "$tmp/dette"
      export GIT_INDEX_FILE="$tmp/index"
      git read-tree "$(head -n 1 <<< "$arbre")"
      git update-index --cacheinfo "100644,$(git hash-object -w "$tmp/dette"),analyse-dette.toml"
      arbre="$(git write-tree)"
      unset GIT_INDEX_FILE
    fi
    git log -1 --format=%B "$ancienne" > "$tmp/message"
    commit="$(git commit-tree -S -p "$dessous" -F "$tmp/message" "$arbre")"
    if [ "$branche" = "$courante" ]; then
      [ -z "$(git status --porcelain)" ] || { echo "$branche : arbre de travail modifié"; exit 1; }
      git reset -q --keep "$commit"
    else
      git update-ref "refs/heads/$branche" "$commit" "$ancienne"
    fi
    echo "$branche : $(git log -1 --format='%h %G? %s' "$branche")"
    dessous="$commit"
  done
}

pousser() {
  local baux=() branche
  for branche in "$@"; do
    baux+=("--force-with-lease=$branche:$(git rev-parse "origin/$branche")")
  done
  git push -q "${baux[@]}" origin "$@"
  for branche in "$@"; do echo "$branche $(git rev-parse "$branche")"; done
}

"$action" "$@"
