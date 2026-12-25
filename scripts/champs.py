#!/usr/bin/env python3
"""Littéraux d'une structure auxquels il manque un champ, sans rien compiler (après l'ajout du champ).

    python3 .claude/scripts/champs.py <dépôt> <Structure> <champ…>
"""
import pathlib
import re
import sys

depot, structure, champs = sys.argv[1], sys.argv[2], sys.argv[3:]
for dossier in ("src", "tests", "fuzz", "examples"):
    for fichier in sorted(pathlib.Path(depot, dossier).rglob("*.rs")):
        source = fichier.read_text(encoding="utf-8")
        for m in re.finditer(rf"\b{structure}\s*\{{", source):
            if re.search(r"(struct|impl|for|enum|mod|->)\s*(\w+::)*$", source[max(0, m.start() - 40) : m.start()]):
                continue
            fin, profondeur = m.end(), 1
            while profondeur and fin < len(source):
                profondeur += {"{": 1, "}": -1}.get(source[fin], 0)
                fin += 1
            corps = source[m.end() : fin]
            for champ in champs if ".." not in corps else ():
                if not re.search(rf"\b{champ}\b", corps):
                    print(f"{fichier}:{source.count(chr(10), 0, m.start()) + 1}: {structure} sans {champ}")
