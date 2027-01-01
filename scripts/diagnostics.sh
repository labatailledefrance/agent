#!/usr/bin/env bash
# Erreurs de type d'un dépôt Rust, essais unitaires compris, sans rien compiler : rust-analyzer sur une
# copie où `#[cfg(test)]` et `#[test]` sont levés (il ignore sinon ce code). Sortie vide : aucune erreur.
# Ne voit ni les emprunts, ni clippy, ni un trait non satisfait.
# Pour `analyse`, les scripts de build ne sont pas lancés (DuckDB se compilerait) : ce qu'ils règlent
# (macros derive, positions de proc-macro2, `bots/`) y paraît faux, seul le reste compte.
#
#   .claude/scripts/diagnostics.sh <dépôt> [error|warning|weak]
set -uo pipefail
ici="$(cd "$(dirname "$0")" && pwd)"
depot="$(cd "$ici/../../$1" && pwd)" || exit 2
nom="$(basename "$depot")"
cache="${XDG_CACHE_HOME:-$HOME/.cache}/labatailledefrance-outils"
copie="$cache/$nom"
mkdir -p "$copie"
rsync -a --delete --exclude .git --exclude target --exclude cache "$depot/" "$copie/" || exit 2
# Dépôts voisins dont il dépend par chemin, le temps d'une série : à jour eux aussi.
sed -n 's/.*path *= *"\.\.\/\([^"\/]*\)".*/\1/p' "$depot/Cargo.toml" | sort -u | while read -r voisin; do
  rsync -a --delete --exclude .git --exclude target --exclude cache "$depot/../$voisin/" "$cache/$voisin/"
done
grep -rl --include='*.rs' '#\[cfg(test)\]\|#\[test\]' "$copie" |
  xargs -r sed -i 's/#\[cfg(test)\]/#[allow(dead_code)]/; s/#\[test\]/#[allow(dead_code)]/'
options=()
grep -q '^name = "libduckdb-sys"' "$copie/Cargo.lock" 2> /dev/null && options=(--disable-build-scripts)
chaine="$(sed -n 's/^channel *= *"\(.*\)"/\1/p' "$copie/rust-toolchain.toml")"
cd "$copie" || exit 2
CARGO_TARGET_DIR="$depot/target" timeout 590 "$ici/doucement.sh" rustup run "$chaine" \
  rust-analyzer -q diagnostics . "${options[@]}" --severity "${2:-error}" > "$cache/$nom.txt" 2>&1
# Sans les dépendances, tout ce qui en vient paraît faux et le reste passe inaperçu : le dire d'abord.
if grep -q 'cargo metadata. failed' "$cache/$nom.txt"; then
  echo "DÉPENDANCES NON RÉSOLUES, le reste ne prouve rien :"
  grep -m1 -A4 'cargo metadata. failed' "$cache/$nom.txt" | cut -c1-420
fi
grep '^at crate' "$cache/$nom.txt" | sed "s/^at crate [^,]*, file .*$nom\///" | sort -u | cut -c1-420 | head -n 60
