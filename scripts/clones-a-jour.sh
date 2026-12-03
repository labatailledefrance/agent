#!/usr/bin/env bash
# Met à jour les clones de la racine, toutes branches comprises : chaque branche distante
# a une branche locale du même nom, avancée en avance rapide sur elle.
# Ne force rien : une branche en avance, qui a divergé, bloquée par des changements
# locaux ou extraite dans un worktree est signalée et laissée telle quelle.
#
#   .claude/scripts/clones-a-jour.sh [dépôt…]   # défaut : tous les clones de la racine
set -uo pipefail

racine="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$racine"
if [ $# -eq 0 ]; then
  for d in .claude .github */; do
    d="${d%/}"
    [ -e "$d/.git" ] && set -- "$@" "$d"
  done
fi

for d in "$@"; do
  if ! git -C "$d" fetch -q --all --prune; then
    echo "$d : fetch en échec"
    continue
  fi
  courante="$(git -C "$d" branch --show-current)"
  # Branches extraites dans un autre worktree que le clone : on n'y touche pas.
  ailleurs="$(git -C "$d" worktree list --porcelain | awk '
    /^worktree / { chemin = substr($0, 10); if (NR == 1) clone = chemin }
    /^branch / && chemin != clone { sub("refs/heads/", "", $2); print $2 }')"
  git -C "$d" for-each-ref --format='%(refname:lstrip=3)' refs/remotes/origin/ | while read -r b; do
    [ "$b" = HEAD ] && continue
    distant="$(git -C "$d" rev-parse "refs/remotes/origin/$b")"
    if ! local="$(git -C "$d" rev-parse -q --verify "refs/heads/$b")"; then
      git -C "$d" branch -q --track "$b" "origin/$b" && echo "$d : $b créée"
      continue
    fi
    [ "$local" = "$distant" ] && continue
    if git -C "$d" merge-base --is-ancestor "$distant" "$local"; then
      echo "$d : $b en avance sur origin (à pousser)"
    elif ! git -C "$d" merge-base --is-ancestor "$local" "$distant"; then
      echo "$d : $b a divergé d'origin, laissée telle quelle"
    elif grep -qxF "$b" <<< "$ailleurs"; then
      echo "$d : $b extraite dans un worktree, laissée telle quelle"
    elif [ "$b" = "$courante" ]; then
      if git -C "$d" merge -q --ff-only "origin/$b" 2> /dev/null; then
        echo "$d : $b avancée (branche en cours)"
      else
        echo "$d : $b bloquée par des changements locaux"
      fi
    else
      git -C "$d" update-ref "refs/heads/$b" "$distant" "$local" && echo "$d : $b avancée"
    fi
  done
  orphelines="$(git -C "$d" for-each-ref --format='%(refname:short) %(upstream:track)' refs/heads/ | awk '$2 == "[gone]" {print $1}' | paste -sd ' ')"
  [ -n "$orphelines" ] && echo "$d : branches locales dont la branche distante a disparu : $orphelines"
done
exit 0
