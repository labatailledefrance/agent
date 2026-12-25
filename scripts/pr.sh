#!/usr/bin/env bash
# Suivi et fusion d'une PR de l'organisation.
#
#   .claude/scripts/pr.sh suivre <dépôt> <PR>            # attend la fin des contrôles (à lancer en tâche de fond)
#   .claude/scripts/pr.sh fusionner <dépôt> <PR> <sha>   # squash, si la tête est <sha> et tout est vert
#   .claude/scripts/pr.sh echec <dépôt> <run> [lignes]   # erreurs du premier job en échec
#   .claude/scripts/pr.sh macos <dépôt> <run>            # relance les jobs restés sans machine, 40 fois au plus
set -uo pipefail
action="${1:-}" depot="labatailledefrance/${2:-}" numero="${3:-}"

suivre() {
  local url="https://github.com/$depot/pull/$numero" etat echecs
  for _ in $(seq 180); do
    etat="$(gh pr checks "$url" --json name,bucket 2> /dev/null)"
    if [ -n "$etat" ] && [ "$etat" != "[]" ]; then
      echecs="$(jq -r '[.[] | select(.bucket == "fail" or .bucket == "cancel") | .name] | join(", ")' <<< "$etat")"
      if [ -n "$echecs" ]; then echo "$depot #$numero, échec : $echecs"; exit 1; fi
      if [ "$(jq '[.[] | select(.bucket == "pending")] | length' <<< "$etat")" = 0 ]; then
        echo "$depot #$numero : vert"
        exit 0
      fi
    fi
    sleep 60
  done
  echo "$depot #$numero : toujours en attente"
  exit 2
}

fusionner() {
  local sha="$1" tete etat rouges
  tete="$(gh pr view "$numero" -R "$depot" --json headRefOid -q .headRefOid 2> /dev/null)"
  if [ "$tete" != "$sha" ]; then echo "$depot #$numero : tête $tete, attendue $sha"; exit 1; fi
  etat="$(gh pr checks "$numero" -R "$depot" --json name,bucket 2> /dev/null)"
  if [ "$(jq length <<< "${etat:-[]}")" = 0 ]; then echo "$depot #$numero : contrôles illisibles"; exit 1; fi
  rouges="$(jq -r '.[] | select(.bucket != "pass" and .bucket != "skipping") | .name + " : " + .bucket' <<< "$etat")"
  if [ -n "$rouges" ]; then echo "$rouges"; exit 1; fi
  gh pr ready "$numero" -R "$depot" > /dev/null 2>&1
  sleep 3
  gh pr merge "$numero" -R "$depot" --squash --match-head-commit "$sha" 2>&1 | tail -n 3
  gh pr view "$numero" -R "$depot" --json state,mergeCommit -q '.state + " " + (.mergeCommit.oid // "")' 2> /dev/null
}

echec() {
  local job
  job="$(gh run view "$numero" -R "$depot" --json jobs \
    -q '[.jobs[] | select(.conclusion == "failure") | .databaseId][0] // empty' 2> /dev/null)"
  [ -n "$job" ] || { echo "aucun job en échec"; exit 1; }
  gh api --allow-escape-sequences "repos/$depot/actions/jobs/$job/logs" 2> /dev/null |
    sed 's/\x1b\[[0-9;]*m//g; s/^[^ ]* //' |
    grep -n '^error\|panicked at\|^failures:\|test result: FAILED\|FAILED$\|^Diff in' -A 14 | head -n "${1:-170}"
}

macos() {
  local etat
  for _ in $(seq 40); do
    until etat="$(gh run view "$numero" -R "$depot" --json status,conclusion -q '.status + " " + .conclusion' 2> /dev/null)" &&
      [[ "$etat" == completed* ]]; do sleep 60; done
    if [ "$etat" = "completed success" ]; then echo "$depot $numero : vert"; exit 0; fi
    if gh run view "$numero" -R "$depot" --json jobs -q '.jobs[] | select(.conclusion == "failure") | .name' 2> /dev/null |
      grep -v discord | grep -q .; then
      echo "$depot $numero : vrai échec"
      exit 1
    fi
    gh run rerun "$numero" -R "$depot" --failed > /dev/null 2>&1
    sleep 45
  done
  echo "$depot $numero : toujours pas de machine"
  exit 2
}

case "$action" in
  suivre | fusionner | echec | macos) "$action" "${@:4}" ;;
  *) sed -n '2,7p' "$0"; exit 2 ;;
esac
