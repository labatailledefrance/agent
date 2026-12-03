#!/usr/bin/env bash
# Met à jour les clones de la racine, toutes branches comprises : chaque branche distante
# a une branche locale du même nom, avancée en avance rapide sur elle ; une branche dont
# la PR est fusionnée (même tête, ou en retard sur elle) est supprimée en local.
# Ne force rien : une branche en avance, qui a divergé, bloquée par des changements
# locaux, en cours ou extraite dans un worktree est signalée et laissée telle quelle.
#
#   .claude/scripts/clones-a-jour.sh [-n] [dépôt…]   # défaut : tous les clones de la racine
#   -n : simulation (fetch seulement, aucune branche locale touchée)
set -uo pipefail

essai=0
if [ "${1:-}" = -n ]; then
  essai=1
  shift
  echo "(simulation : aucune branche locale touchée)"
fi
racine="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$racine"
if [ $# -eq 0 ]; then
  for d in .claude .github */; do
    d="${d%/}"
    [ -e "$d/.git" ] && set -- "$@" "$d"
  done
fi

# git dans le dépôt $d, sauf en simulation.
faire() {
  [ "$essai" = 1 ] || git -C "$d" "$@"
}

# Vrai si le commit $2 est la tête d'une PR fusionnée de la branche $1, ou un ancêtre de cette
# tête (tête cherchée sur GitHub si le clone ne l'a pas : « Merge branch 'main' » fait en ligne).
fusionnee() {
  local nom tete numero
  while read -r nom tete numero; do
    [ "$nom" = "$1" ] || continue
    [ "$tete" = "$2" ] && return 0
    git -C "$d" cat-file -e "$tete^{commit}" 2> /dev/null || git -C "$d" fetch -q origin "refs/pull/$numero/head"
    git -C "$d" merge-base --is-ancestor "$2" "$tete" 2> /dev/null && return 0
  done <<< "$fusionnees"
  return 1
}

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
  # Têtes des PR fusionnées, « branche commit numéro » par ligne.
  if ! fusionnees="$(cd "$d" && gh pr list --state merged --limit 1000 --json headRefName,headRefOid,number \
    --jq '.[] | "\(.headRefName) \(.headRefOid) \(.number)"')"; then
    echo "$d : PR fusionnées illisibles (gh), aucune branche supprimée"
    fusionnees=""
  fi

  # Branches locales dont la PR est fusionnée : supprimées.
  git -C "$d" for-each-ref --format='%(refname:short) %(objectname) %(upstream:track)' refs/heads/ |
    while read -r b local suivi; do
      [ "$b" = main ] && continue
      if fusionnee "$b" "$local"; then
        if [ "$b" = "$courante" ]; then
          echo "$d : $b fusionnée, mais en cours : repasser sur main"
        elif grep -qxF "$b" <<< "$ailleurs"; then
          echo "$d : $b fusionnée, mais extraite dans un worktree"
        else
          faire branch -q -D "$b" && echo "$d : $b supprimée (PR fusionnée)"
        fi
      elif [ "$suivi" = "[gone]" ]; then
        echo "$d : $b n'a plus de branche distante, sans PR fusionnée à sa tête : laissée telle quelle"
      fi
    done

  # Branches distantes : suivies en local et avancées, sauf celles dont la PR est fusionnée.
  restes=""
  for b in $(git -C "$d" for-each-ref --format='%(refname:lstrip=3)' refs/remotes/origin/); do
    [ "$b" = HEAD ] && continue
    distant="$(git -C "$d" rev-parse "refs/remotes/origin/$b")"
    if ! local="$(git -C "$d" rev-parse -q --verify "refs/heads/$b")"; then
      if fusionnee "$b" "$distant"; then
        restes="$restes $b"
      else
        faire branch -q --track "$b" "origin/$b" && echo "$d : $b créée"
      fi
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
      if faire merge -q --ff-only "origin/$b" 2> /dev/null; then
        echo "$d : $b avancée (branche en cours)"
      else
        echo "$d : $b bloquée par des changements locaux"
      fi
    else
      faire update-ref "refs/heads/$b" "$distant" "$local" && echo "$d : $b avancée"
    fi
  done
  [ -n "$restes" ] && echo "$d : branches distantes de PR fusionnées, restées sur GitHub :$restes"
done
exit 0
