#!/usr/bin/env python3
"""Ce que clippy refuserait et que rust-analyzer ne voit pas, sans rien compiler.

    cd <dépôt> && python3 ../.claude/scripts/controles.py [base]     # base : origin/main par défaut

Sur les fichiers `.rs` changés depuis la base : imports qui ne servent pas (hors de leur module d'essais compris),
types trop complexes (`type_complexity`, seuil 250), plus de 7 paramètres (`too_many_arguments`),
`Some(x).filter(|_| …)` (`some_filter`). Approximatif : un trait importé pour ses méthodes est signalé à tort.
"""
import pathlib
import re
import subprocess
import sys

SEUIL_TYPE = 250
PARAMETRES = 7
JETON = re.compile(r"\s+|'[A-Za-z_]\w*(?!')|->|::|\w+|.", re.S)


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True).stdout


def feuilles(arbre):
    """Noms qu'apporte un `use`, accolades comprises."""
    arbre = arbre.strip()
    if "{" not in arbre:
        nom = arbre.split(" as ")[-1].split("::")[-1].strip()
        if nom not in ("*", "_", ""):
            yield nom
        return
    tete, corps = arbre.split("{", 1)
    dernier = tete.rstrip(":").split("::")[-1].strip()
    for morceau in decouper(corps.rsplit("}", 1)[0]):
        yield from [dernier] if morceau == "self" else feuilles(morceau)


def decouper(texte):
    """Morceaux séparés par des virgules, hors de toute parenthèse, crochet, accolade ou chevron."""
    morceaux, debut, profondeur = [], 0, 0
    for k, c in enumerate(texte):
        if c in "([{<":
            profondeur += 1
        elif c in ")]}" or (c == ">" and texte[k - 1] != "-"):
            profondeur -= 1
        elif c == "," and profondeur == 0:
            morceaux.append(texte[debut:k])
            debut = k + 1
    morceaux.append(texte[debut:])
    return [m.strip() for m in morceaux if m.strip()]


def inutiles(source):
    """Imports sans usage, d'un côté le code, de l'autre son module d'essais."""
    code = re.sub(r"//[^\n]*", "", source)
    essais = re.search(r"#\[cfg\(test\)\]\s*(?:pub(?:\([^)]*\))? )?mod \w+ \{", code)
    parties = [(code[: essais.start()], ""), (code[essais.start() :], " (essais)")] if essais else [(code, "")]
    trouves = set()
    for bout, ou in parties:
        for u in re.finditer(r"^ *(pub(?:\([^)]*\))? )?use ([^;]+);", bout, re.M):
            if u.group(1):
                continue
            reste = bout[: u.start()] + bout[u.end() :]
            for nom in feuilles(re.sub(r"\s+", " ", u.group(2))):
                if not re.search(rf"\b{re.escape(nom)}\b", reste):
                    trouves.add((ou, nom))
    return trouves


class Complexite:
    """Score de clippy : 1 par référence, 10 par chemin, tuple ou tableau, multiplié par la profondeur."""

    def __init__(self, texte):
        self.jetons = [j for j in JETON.findall(texte) if not j.isspace()]
        self.i = 0
        self.score = 0
        self.type(1)

    def courant(self):
        return self.jetons[self.i] if self.i < len(self.jetons) else None

    def liste(self, fin, n):
        self.i += 1
        while self.courant() not in (fin, None):
            avant = self.i
            if self.courant() == "=":
                self.i += 1
            self.type(n)
            if self.courant() == ",":
                self.i += 1
            if self.i == avant:  # jeton que cette grammaire ne connaît pas : passer, jamais boucler
                self.i += 1
        self.i += 1

    def type(self, n):
        while (j := self.courant()) is not None and (j in ("mut", "dyn", "const") or j.startswith("'")):
            self.i += 1
        if j in ("&", "*"):
            self.score += n
            self.i += 1
            self.type(n)
        elif j in ("(", "["):
            self.score += 10 * n
            self.liste(")" if j == "(" else "]", n + 1)
        elif j == "impl":
            self.i += 1
            self.chemin(n, False)
        elif j is not None and re.match(r"\w|::", j):
            self.score += 10 * n
            self.chemin(n, True)

    def chemin(self, n, compte):
        while (j := self.courant()) is not None:
            if re.match(r"\w|::", j) or j.startswith("'") or (j == "+" and not compte):
                self.i += 1
            elif j == "<":
                self.liste(">", n + 1 if compte else n)
            elif j == "(" and not compte:
                self.liste(")", n + 1)
            elif j == "->" and not compte:
                self.i += 1
                self.type(n)
            else:
                return


def fin_de_parenthese(texte, k):
    profondeur = 0
    for i in range(k, len(texte)):
        profondeur += {"(": 1, ")": -1}.get(texte[i], 0)
        if profondeur == 0:
            return i
    return len(texte)


def type_du_parametre(parametre):
    """Ce qui suit le premier `:` hors du motif (`Res(a): Res<A>`)."""
    profondeur = 0
    for k, c in enumerate(parametre):
        profondeur += {"(": 1, "[": 1, "{": 1, "<": 1, ")": -1, "]": -1, "}": -1, ">": -1}.get(c, 0)
        if c == ":" and profondeur == 0 and parametre[k + 1 : k + 2] != ":":
            return parametre[k + 1 :]
    return None


def refus(source):
    """Ce que clippy refuserait, hors des imports : (ligne, message)."""
    source = re.sub(r"//[^\n]*", lambda m: " " * len(m.group(0)), source)
    for m in re.finditer(r"\bfn (\w+)(?:<[^({]*>)?\(", source):
        ligne = source.count("\n", 0, m.start()) + 1
        avant = source[max(0, m.start() - 400) : m.start()].rsplit("}", 1)[-1]
        fin = fin_de_parenthese(source, m.end() - 1)
        parametres = decouper(source[m.end() : fin])
        types = [t for t in map(type_du_parametre, parametres) if t]
        retour = re.match(r"\s*->\s*([^{;]*?)(?:\bwhere\b|\{|;)", source[fin + 1 : fin + 500], re.S)
        if retour:
            types.append(retour.group(1))
        if "type_complexity" not in avant:
            for t in types:
                score = Complexite(t).score
                if score > SEUIL_TYPE:
                    yield ligne, f"{m.group(1)} : type à {score} : {re.sub(r'\s+', ' ', t).strip()[:110]}"
        if len(parametres) > PARAMETRES and "too_many_arguments" not in avant:
            yield ligne, f"{m.group(1)} : {len(parametres)} paramètres"
    for m in re.finditer(r"\bSome\((?:[^()]|\([^()]*\))*\)\.filter\(\|_\|", source):
        yield source.count("\n", 0, m.start()) + 1, f"some_filter : {m.group(0)[:80]} (préférer then_some)"


def main():
    base = sys.argv[1] if len(sys.argv) > 1 else "origin/main"
    noms = git("diff", "--name-only", base).split() + git("ls-files", "-o", "--exclude-standard").split()
    for nom in sorted(n for n in set(noms) if n.endswith(".rs") and pathlib.Path(n).exists()):
        source = pathlib.Path(nom).read_text(encoding="utf-8")
        # Ce qui était déjà ainsi dans la base passe la CI : un trait, un import repris par un sous-module, un type au seuil.
        ancienne = git("show", f"{base}:{nom}")
        for ou, importe in sorted(inutiles(source) - inutiles(ancienne)):
            print(f"{nom}{ou} : import inutile ? {importe}")
        admises = {message for _, message in refus(ancienne)}
        for ligne, message in refus(source):
            if message not in admises:
                print(f"{nom}:{ligne} {message}")


main()
