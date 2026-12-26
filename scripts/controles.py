#!/usr/bin/env python3
"""Ce que clippy refuserait et que rust-analyzer ne voit pas, sans rien compiler.

    cd <dépôt> && python3 ../.claude/scripts/controles.py [base]     # base : origin/main par défaut

Sur les fichiers `.rs` changés depuis la base : imports qui ne servent pas (hors de leur module d'essais compris),
types du projet employés sans être importés (rust-analyzer se tait sur `Type::Variante`), modules de même
(`module::fonction()`), types privés dans la
signature d'une fonction qui ne l'est pas (`private_interfaces`), `Default` dérivé ou appelé
sur un type qui n'en a pas (rust-analyzer se tait sur les traits), types trop complexes
(`type_complexity`, seuil 250), plus de 7 paramètres (`too_many_arguments`),
`Some(x).filter(|_| …)` (`some_filter`). Approximatif : un trait importé pour ses méthodes n'est jugé que s'il est
dans `METHODES`, sinon il est signalé à tort.
"""
import pathlib
import re
import subprocess
import sys

SEUIL_TYPE = 250
PARAMETRES = 7
# Type de retour : jusqu'au corps ; un `;` entre crochets donne la longueur d'un tableau.
RETOUR = re.compile(r"\s*->\s*((?:\[(?:[^\[\]]|\[[^\[\]]*\])*\]|[^{;\[])*?)(?:\bwhere\b|\{|;)", re.S)
JETON = re.compile(r"\s+|'[A-Za-z_]\w*(?!')|->|::|\w+|.", re.S)


# Traits qu'on importe pour leurs méthodes : l'import ne sert que si l'une d'elles est appelée. Sans les noms ambigus
# (`take` des itérateurs, `write` des messages de Bevy, `read()` sans tampon des lecteurs de messages).
METHODES = {
    "Read": r"\.(?:read|read_exact|read_to_end|read_to_string)\([^)]",
    "Write": r"\.(?:write_all|write_fmt|flush)\(|\b(?:write|writeln)!",
    "BufRead": r"\.(?:lines|read_line|read_until|fill_buf|consume|split)\(",
    "Seek": r"\.(?:seek|rewind|stream_position)\(",
    "FileExt": r"\.(?:read_exact_at|read_at|write_all_at|write_at|seek_read|seek_write)\(",
    "Hasher": r"\.(?:finish|write|write_u\d+|write_usize)\(",
    "RunSystemOnce": r"\.run_system_once(?:_with)?\(",
    "TraceContextExt": r"\.(?:with_span|with_remote_span_context|span|current_with_span|has_active_span)\(",
    "Tracer": r"\.(?:span_builder|start|start_with_context|build|build_with_context|in_span)\(",
    "IntoClientRequest": r"\.into_client_request\(",
    "AddAudioSource": r"\.add_audio_source\b",
}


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
                emploi = rf"\b{re.escape(nom)}\b"
                if nom in METHODES:
                    emploi += "|" + METHODES[nom]
                if not re.search(emploi, reste):
                    trouves.add((ou, nom))
    return trouves


DEFINITION = re.compile(r"\b(?:struct|enum|trait|type|union|const|static) ([A-Z]\w*)")
EMPLOI = re.compile(r"(?<![\w:.])([A-Z]\w*)(?=\s*::)|(?:(?<!:):|&|<|->)\s*(?:mut |'\w+ )*([A-Z]\w*)\b(?!\s*=)")


def definis():
    """Types publics du dépôt et de la bibliothèque commune."""
    noms = set()
    for racine in ("src", "../beta1-common/src"):
        for f in pathlib.Path(racine).rglob("*.rs"):
            noms.update(re.findall(r"\bpub(?:\([^)]*\))? (?:struct|enum|trait|type) ([A-Z]\w*)", f.read_text(encoding="utf-8")))
    return noms - {"Result", "Option", "Box", "Vec", "String"}


def importes(code):
    """Noms que ce bout de code définit, importe ou prend en générique."""
    connus = set(DEFINITION.findall(code))
    for u in re.finditer(r"^ *(?:pub(?:\([^)]*\))? )?use ([^;]+);", code, re.M):
        connus.update(feuilles(re.sub(r"\s+", " ", u.group(1))))
    for generiques in re.findall(r"(?:fn \w+|impl|struct \w+|enum \w+|trait \w+|type \w+)<([^>]*)", code):
        connus.update(re.findall(r"\b[A-Z]\w*", generiques.split("where")[0]) if ":" in generiques else generiques.split(","))
    return {c.strip() for c in connus}


def inconnus(source, projet):
    """Types du projet que le code d'un fichier, puis ses essais, emploient sans les définir ni les importer ; `super::*`
    donne aux essais ce que le code connaît."""
    code = re.sub(r"//[^\n]*", "", source)
    code = re.sub(r'"(?:[^"\\]|\\.)*"', '""', code)
    essais = re.search(r"#\[cfg\(test\)\]\s*(?:pub(?:\([^)]*\))? )?mod \w+ \{", code)
    parties = [code[: essais.start()], code[essais.end() :]] if essais else [code]
    trouves, connus = set(), set()
    for rang, bout in enumerate(parties):
        connus |= importes(bout)
        globs = re.findall(r"\buse ((?:super|crate)[\w:]*)::\*", bout)
        if [g for g in globs if rang == 0 or g != "super"]:
            break
        employes = {a or b for a, b in EMPLOI.findall(bout)}
        trouves |= {n for n in employes if n in projet and n not in connus}
    return trouves


CHEMIN = re.compile(r"(?<![\w:.$'])([a-z_]\w*)::(?!<)")
TETES = set("crate self super std core alloc str char bool f32 f64 u8 u16 u32 u64 u128 usize i8 i16 i32 i64 i128 isize".split())


def dependances():
    """Crates du dépôt, telles que le code les nomme."""
    noms = set()
    for f in ("Cargo.toml", *map(str, pathlib.Path(".").glob("*/Cargo.toml"))):
        texte = pathlib.Path(f).read_text(encoding="utf-8")
        noms.update(re.findall(r'^([\w-]+)\s*=', texte, re.M))
        noms.update(n for paire in re.findall(r'dependencies\.([\w-]+)\]|^name = "([\w-]+)"', texte, re.M) for n in paire)
    return {n.replace("-", "_") for n in noms if n}


def egares(source, crates):
    """Modules nommés en tête d'un chemin sans être déclarés ni importés dans le fichier."""
    code = re.sub(r"//[^\n]*", "", source)
    code = re.sub(r'"(?:[^"\\]|\\.)*"', '""', code)
    code = re.sub(r"#!?\[[^\]]*\]", "", code)
    if re.search(r"\buse (?:super|crate)[\w:]*::\*", code.split("mod tests {")[0]):
        return set()
    connus = TETES | crates | set(re.findall(r"\bmod (\w+)", code))
    for u in re.finditer(r"\buse ([^;]+);", code):
        connus.update(feuilles(re.sub(r"\s+", " ", u.group(1))))
    return set(CHEMIN.findall(re.sub(r"\buse [^;]+;", "", code))) - connus


def prives(source):
    """Types privés du fichier dans la signature d'une de ses fonctions `pub`, alias compris : (ligne, message)."""
    code = re.sub(r"//[^\n]*", lambda m: " " * len(m.group(0)), source)
    caches = set(re.findall(r"^(?:struct|enum) ([A-Z]\w*)", code, re.M))
    for nom, corps in re.findall(r"^type ([A-Z]\w*)[^=;]*=(.*?);$", code, re.M | re.S):
        if caches & set(re.findall(r"\w+", corps)):
            caches.add(nom)
    for m in re.finditer(r"^pub(?:\([^)]*\))? (?:const )?fn (\w+)([^{;]*)", code, re.M):
        for nom in sorted(caches & set(re.findall(r"\w+", m.group(2)))):
            yield code.count("\n", 0, m.start()) + 1, f"{m.group(1)} : {nom} est plus privé qu'elle"


def sans_defaut():
    """Types du dépôt et de la bibliothèque commune qui n'ont pas de valeur par défaut."""
    definis, avec = set(), set()
    for racine in ("src", "../beta1-common/src"):
        for f in pathlib.Path(racine).rglob("*.rs"):
            code = re.sub(r"//[^\n]*", "", f.read_text(encoding="utf-8"))
            for attributs, nom in re.findall(r"((?:#\[[^\]]*\]\s*)*)(?:pub(?:\([^)]*\))? )?(?:struct|enum) ([A-Z]\w*)", code):
                definis.add(nom)
                if re.search(r"\bDefault\b", attributs):
                    avec.add(nom)
            avec.update(re.findall(r"\bDefault for ([A-Z]\w*)", code))
    return definis - avec - {"Arc", "Mutex", "Instant"}


def defauts(source, sans):
    """`derive(Default)` dont un champ n'en a pas, et `Type::default()` d'un type qui n'en a pas : (ligne, message)."""
    code = re.sub(r"//[^\n]*", lambda m: " " * len(m.group(0)), source)
    structures = r"#\[derive\([^)]*\bDefault\b[^)]*\)\]\s*(?:#\[[^\]]*\]\s*)*(?:pub(?:\([^)]*\))? )?struct (\w+)[^{;(]*([{(])"
    for m in re.finditer(structures, code):
        fermante = "}" if m.group(2) == "{" else ")"
        corps = code[m.end() : code.find("\n}" if fermante == "}" else ");", m.end())]
        for champ in decouper(corps):
            type_ = type_du_parametre(champ) if fermante == "}" else re.sub(r"^\s*pub(\([^)]*\))? ", "", champ)
            for nom in re.findall(r"^[\s(\[]*(?:\w+::)*([A-Z]\w*)", type_ or ""):
                if nom in sans:
                    yield code.count("\n", 0, m.start()) + 1, f"{m.group(1)} : Default, mais {nom} n'en a pas"
    for m in re.finditer(r"\b([A-Z]\w*)::default\(\)", code):
        if m.group(1) in sans:
            yield code.count("\n", 0, m.start()) + 1, f"{m.group(1)}::default() n'existe pas"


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
            while self.courant() == ";" or (self.i > avant and self.jetons[self.i - 1] == ";"):
                self.i += 1  # longueur d'un tableau : pas un type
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
        retour = RETOUR.match(source[fin + 1 : fin + 500])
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
    projet, sans, crates = definis(), sans_defaut(), dependances()
    noms = git("diff", "--name-only", base).split() + git("ls-files", "-o", "--exclude-standard").split()
    for nom in sorted(n for n in set(noms) if n.endswith(".rs") and pathlib.Path(n).exists()):
        source = pathlib.Path(nom).read_text(encoding="utf-8")
        # Ce qui était déjà ainsi dans la base passe la CI : un trait, un import repris par un sous-module, un type au seuil.
        ancienne = git("show", f"{base}:{nom}")
        for ou, importe in sorted(inutiles(source) - inutiles(ancienne)):
            print(f"{nom}{ou} : import inutile ? {importe}")
        for inconnu in sorted(inconnus(source, projet) - inconnus(ancienne, projet)):
            print(f"{nom} : type jamais importé ? {inconnu}")
        for module in sorted(egares(source, crates) - egares(ancienne, crates)):
            print(f"{nom} : module jamais importé ? {module}")
        admises = {message for _, message in [*refus(ancienne), *defauts(ancienne, sans), *prives(ancienne)]}
        for ligne, message in [*refus(source), *defauts(source, sans), *prives(source)]:
            if message not in admises:
                print(f"{nom}:{ligne} {message}")


main()
