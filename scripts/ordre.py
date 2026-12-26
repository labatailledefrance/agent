#!/usr/bin/env python3
"""Systèmes Bevy sans ordre entre eux qui touchent la même donnée (l'un l'écrit) : ce que le serveur refuse au
démarrage, et que rust-analyzer ne voit pas.

Depuis la racine, après `analyse indexer beta1-server` :

    python3 .claude/scripts/ordre.py [planification]

Sortie vide : rien à signaler. L'ordre vient des sources (`add_systems`, `configure_sets`), les accès de l'index. Deux
requêtes que leurs filtres séparent (`With`, `Without`) ne sont pas en conflit. Ne voit pas les systèmes génériques
(`etat::lus::<M>`), ni les accès exclusifs au monde. Il lit l'ordre deux fois, sans puis avec le rejeu d'une partie, dont
les contraintes n'existent qu'au rejeu. Il signale aussi deux systèmes que seuls les points de
synchronisation de Bevy ordonnent : un ordre dû au hasard, à déclarer.
"""

import os
import re
import subprocess
import sys
from collections import defaultdict

DEPOT = "beta1-server"
CAISSE = "beta1_server"
# Le rejeu d'une partie remplace le réseau : ses systèmes ne sont branchés qu'avec lui, et leur ordre ne vaut que là.
REJEU = "src/enregistrement/rejeu.rs"
PLAN = sys.argv[1] if len(sys.argv) > 1 else "FixedUpdate"


def table(requete):
    sortie = subprocess.run(["analyse/target/release/analyse", "sql", requete], capture_output=True, text=True)
    lignes = [l for l in sortie.stdout.splitlines() if l.startswith("|")]
    if not lignes:
        sys.exit(sortie.stderr or "aucune donnée : lancer `analyse indexer beta1-server`")
    cellules = [[c.strip() for c in l.strip().strip("|").split(" | ")] for l in lignes]
    tetes = [c.strip() for c in lignes[0].strip().strip("|").split("|")]
    return [dict(zip(tetes, c)) for c in cellules[2:]]


def scinder(texte, separateur=","):
    """Coupe au séparateur, hors des accolades, parenthèses et chevrons."""
    morceaux, profondeur, debut = [], 0, 0
    for i, c in enumerate(texte):
        if c in "{(<[":
            profondeur += 1
        elif c in "})>]":
            profondeur -= 1
        elif c == separateur and profondeur == 0:
            morceaux.append(texte[debut:i])
            debut = i + 1
    return [m.strip() for m in morceaux + [texte[debut:]] if m.strip()]


def deplier(arbre, prefixe=""):
    """`a::{b, c::d as e}` → nom local, chemin."""
    arbre = arbre.strip()
    k = arbre.find("{")
    if k >= 0:
        base = prefixe + arbre[:k]
        for m in scinder(arbre[k + 1 : arbre.rindex("}")]):
            yield from deplier(m, base)
        return
    chemin, _, alias = arbre.partition(" as ")
    chemin = (prefixe + chemin).strip()
    if chemin.endswith("::self"):
        chemin = chemin[:-6]
    yield (alias.strip() or chemin.rsplit("::", 1)[-1]), chemin


def module(fichier):
    m = fichier.removeprefix("src/").removesuffix(".rs")
    return "::".join([CAISSE] + [x for x in m.split("/") if x not in ("mod", "lib")])


class Fichier:
    def __init__(self, chemin):
        self.module = module(chemin)
        with open(os.path.join(DEPOT, chemin), encoding="utf-8") as f:
            self.texte = f.read()
        self.lignes = self.texte.splitlines()
        self.imports = {}
        for u in re.findall(r"^(?:pub(?:\([^)]*\))? )?use ([^;]+);", self.texte, re.M):
            for nom, chemin in deplier(re.sub(r"\s+", " ", u)):
                self.imports[nom] = self.absolu(chemin)

    def absolu(self, chemin):
        tete, _, reste = chemin.partition("::")
        if tete == "crate":
            return f"{CAISSE}::{reste}"
        if tete == "self":
            return f"{self.module}::{reste}"
        m = self.module
        while tete == "super":
            m = m.rsplit("::", 1)[0]
            tete, _, reste = reste.partition("::")
            chemin = f"{m}::{tete}" + (f"::{reste}" if reste else "")
        # Un sous-module de ce fichier, nommé sans `self::`.
        if re.search(rf"^\s*(?:pub(?:\([^)]*\))? )?mod {re.escape(tete)};", self.texte, re.M):
            return f"{self.module}::{chemin}"
        return chemin


fichiers = {}


def fichier(chemin):
    if chemin not in fichiers:
        fichiers[chemin] = Fichier(chemin)
    return fichiers[chemin]


connus = set()


def resoudre(nom, chemin):
    """Chemin complet d'un ensemble ou d'un système nommé dans un fichier."""
    f = fichier(chemin)
    nom = re.sub(r"::<.*>$", "", nom.strip())
    variable = re.search(rf"\blet {re.escape(nom)} = ([\w:]+);", f.texte)
    nom = variable.group(1) if variable else nom
    if nom.startswith(("crate::", "super::", "self::")):
        plein = f.absolu(nom)
    else:
        tete, _, reste = nom.partition("::")
        base = f.imports.get(tete, f"{f.module}::{tete}")
        plein = base + (f"::{reste}" if reste else "")
    if plein in connus:
        return plein
    # Réexporté : le seul de ce nom sous le même module.
    parent, _, dernier = plein.rpartition("::")
    trouves = [c for c in connus if c.startswith(parent + "::") and c.endswith("::" + dernier)]
    return trouves[0] if len(trouves) == 1 else plein


def fermante(texte, k):
    """Position de la parenthèse qui ferme celle de `k`."""
    profondeur = 0
    for i in range(k, len(texte)):
        profondeur += {"(": 1, ")": -1}.get(texte[i], 0)
        if profondeur == 0:
            return i
    return len(texte)


# Graphe : le début et la fin de chaque système et de chaque ensemble.
suivants = defaultdict(set)
branches = defaultdict(int)
groupes = 0


def contient(ensemble, membre):
    suivants[(ensemble, 0)].add((membre, 0))
    suivants[(membre, 1)].add((ensemble, 1))


def avant(a, b):
    suivants[(a, 1)].add((b, 0))


def noter(expression, chemin, systemes):
    """Lit `(a, b.after(c)).chain().in_set(D)` ; rend son nœud."""
    global groupes
    e = expression.strip()
    if e.startswith("("):
        k = fermante(e, 0)
        membres = [noter(m, chemin, systemes) for m in scinder(e[1:k])]
        groupes += 1
        n, reste = f"groupe {groupes}", e[k + 1 :]
        for m in membres:
            contient(n, m)
    else:
        m = re.match(r"\w+(?:::\w+)*(?:::<[^()]*?>)?", e)
        if not m:
            return f"inconnu : {e[:40]}"
        membres, n, reste = [], resoudre(m.group(), chemin), e[m.end() :]
        if systemes:
            branches[n] += 1
            if branches[n] > 1 or "<" in m.group():
                n = f"{n}#{branches[n]}"
    suivants[(n, 0)].add((n, 1))
    while m := re.match(r"\s*\.(\w+)\s*\(", reste):
        k = fermante(reste, m.end() - 1)
        argument, methode = reste[m.end() : k].strip(), m.group(1)
        reste = reste[k + 1 :]
        if methode == "chain":
            for a, b in zip(membres, membres[1:]):
                avant(a, b)
        elif methode == "in_set":
            contient(resoudre(argument, chemin), n)
        elif methode == "after":
            avant(resoudre(argument, chemin), n)
        elif methode == "before":
            avant(n, resoudre(argument, chemin))
    return n


releve = f"depot = '{DEPOT}'"
for x in table(f"select chemin from v_types where {releve}"):
    connus.add(x["chemin"])
index = {s["systeme"] for s in table(f"select systeme, planification from v_systemes where {releve}") if s["planification"] == PLAN}
connus |= index
def atteints(depart):
    vus, pile = set(), [depart]
    while pile:
        for y in suivants[pile.pop()]:
            if y not in vus:
                vus.add(y)
                pile.append(y)
    return vus


def graphe(rejeu):
    """Pour chaque système branché, ceux qui passent après lui, avec ou sans le rejeu d'une partie."""
    suivants.clear()
    branches.clear()
    for dossier, _, noms in os.walk(os.path.join(DEPOT, "src")):
        for nom in sorted(noms):
            if not nom.endswith(".rs"):
                continue
            chemin = os.path.relpath(os.path.join(dossier, nom), DEPOT)
            if chemin == REJEU and not rejeu:
                continue
            texte = re.sub(r"//[^\n]*", "", fichier(chemin).texte.split("#[cfg(test)]\nmod tests")[0])
            for m in re.finditer(r"\b(add_systems|configure_sets)\s*\(", texte):
                arguments = scinder(texte[m.end() : fermante(texte, m.end() - 1)])
                if len(arguments) >= 2 and arguments[0] == PLAN:
                    noter(arguments[1], chemin, m.group(1) == "add_systems")
    for n in {n for n, _ in list(suivants)} | {n for v in list(suivants.values()) for n, _ in v}:
        suivants[(n, 0)].add((n, 1))
    if rejeu:
        for n in sorted(index - set(branches)):
            if n.startswith(CAISSE + "::") and n not in {b.split("#")[0] for b in branches}:
                print(f"branché par un code que ce contrôle ne lit pas : {n}")
    noms_systemes = sorted(n for n, k in branches.items() if k == 1 and n in index)
    apres = {n: {m for m, bout in atteints((n, 1)) if bout == 0} for n in noms_systemes}
    for n in noms_systemes:
        if n in apres[n]:
            print(f"cycle d'ordre{' au rejeu' if rejeu else ''} : {n}")
    return apres


LIT, ECRIT = {"lecture", "change", "declencheur"}, {"ecriture"}
acces = defaultdict(list)
filtres = defaultdict(lambda: (set(), set()))
for a in table(f"select * from v_acces where {releve}"):
    cle = (a["systeme"], a["parametre"])
    if a["genre"] == "composant":
        if a["mode"] == "avec" or a["mode"] in LIT | ECRIT and a["optionnel"] == "non":
            filtres[cle][0].add(a["donnee"])
        if a["mode"] == "sans":
            filtres[cle][1].add(a["donnee"])
    if a["mode"] in LIT | ECRIT and a["genre"] in ("composant", "ressource", "message"):
        acces[(a["genre"], a["donnee"])].append((a["systeme"], a["mode"] in ECRIT, cle))


def separees(p, q):
    """Deux requêtes que leurs filtres séparent ; pas celles d'un tuple, où l'index les confond."""
    if p[1].startswith("(") or q[1].startswith("("):
        return False
    return filtres[p][0] & filtres[q][1] or filtres[q][0] & filtres[p][1]


conflits = defaultdict(set)
for apres in (graphe(False), graphe(True)):
    for (genre, donnee), v in acces.items():
        v = [x for x in v if x[0] in apres]
        for i, (s, e, p) in enumerate(v):
            for t, f, q in v[i + 1 :]:
                # Le rejeu remplace le réseau : jamais les deux ensemble.
                if "::enregistrement::rejeu::" in s + t:
                    continue
                if s == t or not (e or f) or t in apres[s] or s in apres[t]:
                    continue
                if genre == "composant" and separees(p, q):
                    continue
                conflits[tuple(sorted((s, t)))].add(donnee.removeprefix(CAISSE + "::"))
for (s, t), d in sorted(conflits.items()):
    print(f"sans ordre : {s.removeprefix(CAISSE + '::')} et {t.removeprefix(CAISSE + '::')} sur {', '.join(sorted(d))}")
