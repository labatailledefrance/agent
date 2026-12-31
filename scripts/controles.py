#!/usr/bin/env python3
"""Ce que clippy refuserait et que rust-analyzer ne voit pas, sans rien compiler.

    cd <dépôt> && python3 ../.claude/scripts/controles.py [base]     # base : origin/main par défaut

Sur les fichiers `.rs` changés depuis la base : imports qui ne servent pas (hors de leur module d'essais compris),
noms importés deux fois, variables locales qui ne servent pas,
types du projet employés sans être importés (rust-analyzer se tait sur `Type::Variante`), modules de même
(`module::fonction()`), types privés dans la
signature d'une fonction qui ne l'est pas (`private_interfaces`), `Default` dérivé ou appelé
sur un type qui n'en a pas (rust-analyzer se tait sur les traits), types trop complexes
(`type_complexity`, seuil 250), plus de 7 paramètres (`too_many_arguments`),
`Some(x).filter(|_| …)` (`some_filter`), `c.then(|| …)` sans rien à différer (`unnecessary_lazy_evaluations`).
Approximatif : un trait importé pour ses méthodes n'est jugé que s'il est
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


USE = re.compile(r"^( *)(pub(?:\([^)]*\))? )?use ([^;]+);", re.M)


def portee(code, debut):
    """Bloc entre accolades où se trouve `debut`, le code entier hors de tout bloc : ce que voit un `use` local."""
    niveau, k = 0, debut
    while k > 0 and niveau >= 0:
        k -= 1
        niveau += {"}": 1, "{": -1}.get(code[k], 0)
    if niveau >= 0:
        return 0, len(code)
    niveau, fin = 1, debut
    while fin < len(code) and niveau > 0:
        niveau += {"{": 1, "}": -1}.get(code[fin], 0)
        fin += 1
    return k, fin


def parties(source):
    """Le code et son module d'essais, sans commentaires, et comment les nommer."""
    code = re.sub(r"//[^\n]*", "", source)
    essais = re.search(r"#\[cfg\(test\)\]\s*(?:pub(?:\([^)]*\))? )?mod \w+ \{", code)
    return [(code[: essais.start()], ""), (code[essais.start() :], " (essais)")] if essais else [(code, "")]


def doubles(source):
    """Types importés deux fois, ou importés et définis, dans un même module (E0252, E0255) ; un `use` ou une définition
    sous `#[cfg]` peut avoir son double."""
    trouves = set()
    for bout, ou in parties(source):
        marge = "    " if ou else ""
        # Les attributs juste au-dessus d'un élément.
        conditionnel = lambda debut: "#[cfg" in re.search(r"(?:^ *#\[[^\n]*\]\n)*\Z", bout[:debut], re.M).group()
        importes = [
            nom
            for u in USE.finditer(bout)
            if u.group(1) == marge and not conditionnel(u.start())
            for nom in feuilles(re.sub(r"\s+", " ", u.group(3)))
        ]
        definition = rf"^{marge}(?:pub(?:\([^)]*\))? )?(?:struct|enum|trait|type|const|static) ([A-Z]\w*)"
        definis = {d.group(1) for d in re.finditer(definition, bout, re.M) if not conditionnel(d.start())}
        noms = [nom for nom in [*importes, *definis] if nom[0].isupper()]
        trouves |= {(ou, nom) for nom in noms if noms.count(nom) > 1}
    return trouves


def oubliees(source):
    """Variables d'une fonction que rien ne relit (`unused_variables`) : souvent ce que laisse une extraction."""
    code = re.sub(r"//[^\n]*", "", source)
    trouves = set()
    for f in re.finditer(r"^( *)(?:pub(?:\([^)]*\))? )?(?:const )?fn (\w+)[\s\S]*?^\1\}", code, re.M):
        for v in re.finditer(r"\blet (?:mut )?([a-z]\w*)(?:: [^=;]+)? = ", f.group()):
            if not re.search(rf"\b{v.group(1)}\b", f.group()[v.end() :]):
                trouves.add((f.group(2), v.group(1)))
    return trouves


def inutiles(source):
    """Imports sans usage, d'un côté le code, de l'autre son module d'essais ; un `use` local ne sert que dans son bloc, et
    un autre `use` du même nom n'est pas un usage."""
    trouves = set()
    for bout, ou in parties(source):
        for u in USE.finditer(bout):
            if u.group(2):
                continue
            debut, fin = portee(bout, u.start()) if u.group(1) else (0, len(bout))
            reste = USE.sub("", bout[debut : u.start()] + bout[u.end() : fin])
            for nom in feuilles(re.sub(r"\s+", " ", u.group(3))):
                emploi = rf"\b{re.escape(nom)}\b"
                # Un module (`a::b::{self}`) ne sert que devant `::` : une variable du même nom n'est pas un usage.
                if re.search(rf"\b{re.escape(nom)}::\{{(?:[^{{}}]*,)? *self\b", u.group(3)):
                    emploi = rf"(?<![\w:.]){re.escape(nom)}::"
                if nom in METHODES:
                    emploi += "|" + METHODES[nom]
                if not re.search(emploi, reste):
                    trouves.add((ou, nom))
    return trouves


DEFINITION = re.compile(r"\b(?:struct|enum|trait|type|union|const|static) ([A-Z]\w*)")
EMPLOI = re.compile(
    r"(?<![\w:.])([A-Z]\w*)(?=\s*::)|(?:(?<!:):|&|<|->)\s*(?:mut |'\w+ )*([A-Z]\w*)\b(?!\s*=)|[(\[=]\s*([A-Z]\w*)(?=\s*\{)"
)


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


def parent(fichier):
    """Fichier du module d'au-dessus."""
    dossier = fichier.parent.parent if fichier.name == "mod.rs" else fichier.parent
    choix = [dossier.with_suffix(".rs"), dossier / "mod.rs", dossier / "lib.rs", dossier / "main.rs"]
    return next((f for f in choix if f != fichier and f.exists()), None)


def herites(fichier):
    """Noms que `use super::*` donne à ce fichier : ce que le module d'au-dessus définit et importe, lui-même compris."""
    haut = parent(fichier)
    if haut is None:
        return set()
    code = re.sub(r"//[^\n]*", "", haut.read_text(encoding="utf-8")).split("#[cfg(test)]\nmod ")[0]
    return importes(code) | (herites(haut) if re.search(r"^use super::\*;", code, re.M) else set())


def inconnus(fichier, source, projet):
    """Types du projet que le code d'un fichier, puis ses essais, emploient sans les définir ni les importer ; `super::*`
    donne aux essais ce que le code connaît, et à un sous-module ce que connaît celui d'au-dessus."""
    code = re.sub(r"//[^\n]*", "", source)
    code = re.sub(r'"(?:[^"\\]|\\.)*"', '""', code)
    essais = re.search(r"#\[cfg\(test\)\]\s*(?:pub(?:\([^)]*\))? )?mod \w+ \{", code)
    parties = [code[: essais.start()], code[essais.end() :]] if essais else [code]
    trouves, connus = set(), set()
    for rang, bout in enumerate(parties):
        connus |= importes(bout)
        globs = re.findall(r"\buse ((?:super|crate)[\w:]*)::\*", bout)
        if [g for g in globs if g != "super"]:
            break
        if rang == 0 and globs:
            connus |= herites(fichier)
        employes = {next(filter(None, noms)) for noms in EMPLOI.findall(bout)}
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


def absents(source):
    """Modules `crate::module` que la crate ne déclare pas."""
    racines = [f for f in (pathlib.Path("src/lib.rs"), pathlib.Path("src/main.rs")) if f.exists()]
    declares = set()
    for f in racines:
        texte = f.read_text(encoding="utf-8")
        declares |= set(re.findall(r"\bmod (\w+)", texte))
        for u in re.finditer(r"\buse ([^;]+);", texte):
            declares.update(feuilles(re.sub(r"\s+", " ", u.group(1))))
    code = re.sub(r"//[^\n]*", "", source)
    return set(re.findall(r"(?<!\$)\bcrate::([a-z_]\w*)::", code)) - declares if racines else set()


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
    """Score de clippy : 1 par référence, 10 par chemin, tuple ou tableau, 20 par `dyn`, 50 par pointeur de fonction ou
    par `dyn` qui prend une référence, multiplié par la profondeur."""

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
        while (j := self.courant()) is not None and (j in ("mut", "const") or j.startswith("'")):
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
        elif j == "dyn":
            self.i += 1
            debut, score = self.i, self.score
            self.chemin(n, False)
            if any(x == "&" or (x.startswith("'") and x != "'static") for x in self.jetons[debut : self.i]):
                self.i, self.score = debut, score + 50 * n
                self.chemin(n + 1, False)
            else:
                self.score += 20 * n
        elif j == "fn":
            self.i += 1
            self.score += 50 * n
            self.chemin(n + 1, False)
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


def fin_de_bloc(texte, k):
    """Position de l'accolade qui ferme celle en `k`."""
    n = 0
    for i in range(k, len(texte)):
        n += {"{": 1, "}": -1}.get(texte[i], 0)
        if n == 0:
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


def jusqu_a(texte, k, fins):
    """Où finit ce qui commence en `k` : le premier de `fins` hors de toute parenthèse."""
    profondeur = 0
    for i in range(k, min(len(texte), k + 2000)):
        c = texte[i]
        if profondeur == 0 and c in fins:
            return i
        if c == ">" and texte[i - 1] in "-=":
            continue
        profondeur += {"(": 1, "[": 1, "{": 1, "<": 1, ")": -1, "]": -1, "}": -1, ">": -1}.get(c, 0)
        if profondeur < 0:
            return i
    return len(texte)


def types_declares(source):
    """Types écrits hors des signatures : ceux des `let`, des constantes et des champs ; (position, type)."""
    for m in re.finditer(r"\b(?:let|const|static) (?!fn\b)", source):
        fin = jusqu_a(source, m.end(), "=;")
        t = type_du_parametre(source[m.end() : fin])
        if t:
            yield m.start(), t
    for m in re.finditer(r"\bstruct \w+(?:<[^{(;]*>)?\s*\{", source):
        k = m.end()
        while k < len(source) and source[k] != "}":
            fin = jusqu_a(source, k, ",}")
            champ = re.sub(r'"(?:[^"\\]|\\.)*"', '""', source[k:fin])
            champ = re.sub(r"#\[(?:[^\[\]]|\[[^\]]*\])*\]", "", champ)
            t = type_du_parametre(champ)
            if t:
                yield k + len(source[k:fin]) - len(source[k:fin].lstrip()), t
            if fin <= k and source[fin : fin + 1] != ",":
                break
            k = fin + 1 if source[fin : fin + 1] == "," else fin
    for m in re.finditer(r"\bstruct \w+(?:<[^{(;]*>)?\(", source):
        for champ in decouper(source[m.end() : fin_de_parenthese(source, m.end() - 1)]):
            yield m.start(), re.sub(r"^\s*pub(?:\([^)]*\))? ", "", champ)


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
        # Un paramètre déjà emprunté, seul à être passé : `f(&x)` au lieu de `f(x)`.
        ouvre = source.find("{", fin)
        corps = source[ouvre : fin_de_bloc(source, ouvre)] if 0 <= ouvre < fin + 400 else ""
        for p in parametres:
            x = re.fullmatch(r"\s*(\w+): &(?!mut\b).*", p, re.S)
            if not x or re.search(rf"\blet (?:mut )?{x.group(1)}\b|\|{x.group(1)}\||\b(?:for|if let|while let)\b[^{{;]*\b{x.group(1)}\b[^{{;]*(?:in|=)", corps):
                continue
            for e in re.finditer(rf"(?<=[(,] )&{x.group(1)}\)|(?<=\()&{x.group(1)}\)", corps):
                # `contains(&x)` et ses semblables veulent une référence à l'élément, lui-même une référence.
                if re.search(r"\.(?:contains|zip|cmp|eq|ne|get|remove|binary_search|total_cmp)\($", corps[: e.start()]):
                    continue
                yield source.count("\n", 0, ouvre + e.start()) + 1, f"&{x.group(1)} : déjà une référence"
        if len(parametres) > PARAMETRES and "too_many_arguments" not in avant:
            yield ligne, f"{m.group(1)} : {len(parametres)} paramètres"
    for debut, t in types_declares(source):
        score = Complexite(t).score
        # L'exception est sur le type, ou sur la fonction où il est.
        fonction = max((m.start() for m in re.finditer(r"\n *(?:pub(?:\([^)]*\))? )?fn ", source[:debut])), default=0)
        exceptions = source[max(0, debut - 200) : debut] + source[max(0, fonction - 200) : fonction]
        if score > SEUIL_TYPE and "type_complexity" not in exceptions:
            yield source.count("\n", 0, debut) + 1, f"type à {score} : {re.sub(r'\s+', ' ', t).strip()[:110]}"
    for m in re.finditer(r"\bSome\((?:[^()]|\([^()]*\))*\)\.filter\(\|_\|", source):
        yield source.count("\n", 0, m.start()) + 1, f"some_filter : {m.group(0)[:80]} (préférer then_some)"
    # Une fermeture sans appel, indice, division ni conversion. Des entiers qui pourraient déborder la gardent, et les
    # types ne se voient pas d'ici : avec un calcul, seuls un champ ou un littéral flottant disent qu'il n'y en a pas.
    for m in re.finditer(r"\.then\(\|\| ([^()\[\]{}/%!?\"]+)\)", source):
        e = m.group(1)
        if not re.search(r"<<|>>|\bas\b", e) and (not re.search(r" [-+*] ", e) or re.search(r"\w\.\w", e)):
            yield source.count("\n", 0, m.start()) + 1, f"then(|| {e[:80]}) : préférer then_some"
    # Un champ donné juste après `default()`, sans que sa valeur lise la variable.
    for m in re.finditer(r"\blet mut (\w+)(?:: [^=;]+)? = (?:\w+::)*default\(\);\s*\1\.\w+ = ([^;]*);", source):
        if not re.search(rf"\b{m.group(1)}\b", m.group(2)):
            yield source.count("\n", 0, m.start()) + 1, f"{m.group(1)} : champ donné après default() (préférer .. default())"
    for m in re.finditer(r"\bchunks_exact(_mut)?\(\d+\)", source):
        yield source.count("\n", 0, m.start()) + 1, f"{m.group(0)} : préférer as_chunks{m.group(1) or ''}::<N>().0"
    # Clippy ne le dit que d'un entier non signé, dont il est sûr du type.
    for m in re.finditer(r"[\w)]+ % (?!2 )\w+ [!=]= 0\b", source):
        yield source.count("\n", 0, m.start()) + 1, f"{m.group(0)} : is_multiple_of ? (entier non signé)"
    # `filter` et `find` prêtent leur élément : la fermeture y sert souvent à déréférencer.
    for m in re.finditer(r"(?<!filter)(?<!find)\((?:move )?\|(\w+)\| ((?:\w+::)*[a-z]\w*)\(\1\)\)", source):
        yield source.count("\n", 0, m.start()) + 1, f"{m.group(0)} : préférer {m.group(2)} lui-même"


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
        for fonction, variable in sorted(oubliees(source) - oubliees(ancienne)):
            print(f"{nom} : {fonction}, variable inutile ? {variable}")
        for ou, importe in sorted(doubles(source) - doubles(ancienne)):
            print(f"{nom}{ou} : nom pris deux fois : {importe}")
        fichier = pathlib.Path(nom)
        for inconnu in sorted(inconnus(fichier, source, projet) - inconnus(fichier, ancienne, projet)):
            print(f"{nom} : type jamais importé ? {inconnu}")
        for module in sorted(egares(source, crates) - egares(ancienne, crates)):
            print(f"{nom} : module jamais importé ? {module}")
        if nom.startswith("src/"):
            for module in sorted(absents(source) - absents(ancienne)):
                print(f"{nom} : crate::{module} n'existe pas")
        admises = {message for _, message in [*refus(ancienne), *defauts(ancienne, sans), *prives(ancienne)]}
        for ligne, message in [*refus(source), *defauts(source, sans), *prives(source)]:
            if message not in admises:
                print(f"{nom}:{ligne} {message}")


main()
