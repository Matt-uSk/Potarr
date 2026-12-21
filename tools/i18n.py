#!/usr/bin/env python3
"""Traductions de potarr.

Le français est la langue source : les phrases françaises de l'interface servent
de clés. Chaque fichier <app>/locales/<code>.json traduit ces phrases.

  python3 tools/i18n.py check            # liste ce qui manque dans chaque langue
  python3 tools/i18n.py update <code>    # ajoute les phrases manquantes (valeur vide) à <code>.json

Une valeur vide = pas encore traduite : l'interface affiche alors le français.
Les messages renvoyés par le serveur ou l'agent (erreurs, états) sont listés dans
tools/messages.txt ; « {x} » y marque une partie variable.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APPS = ["server", "agent"]
STR = r'"((?:[^"\\]|\\.)*)"'
PATTERNS = [
    re.compile(r"\bt\(\s*" + STR),
    re.compile(r"\bN_\(\s*" + STR),
    re.compile(r"\btn\([^,]+,\s*" + STR + r"\s*,\s*" + STR),
    re.compile(r'data-i18n(?:-label)?="([^"]+)"'),
]


def ui_keys(app):
    keys = set()
    for name in ("app.js", "index.html"):
        path = os.path.join(ROOT, app, "static", name)
        with open(path, encoding="utf-8") as fh:
            src = fh.read()
        for pat in PATTERNS:
            for m in pat.finditer(src):
                for g in m.groups():
                    if g:
                        keys.add(json.loads(f'"{g}"') if "\\" in g else g)
    return keys


def message_keys():
    path = os.path.join(ROOT, "tools", "messages.txt")
    if not os.path.exists(path):
        return set()
    with open(path, encoding="utf-8") as fh:
        return {ln.rstrip("\n") for ln in fh if ln.strip() and not ln.startswith("#")}


def locales(app):
    d = os.path.join(ROOT, app, "locales")
    return {f[:-5]: os.path.join(d, f) for f in sorted(os.listdir(d)) if f.endswith(".json")}


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    msgs = message_keys()
    missing_total = 0
    for app in APPS:
        keys = ui_keys(app) | msgs
        for code, path in locales(app).items():
            if code == "fr":
                continue
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            missing = sorted(k for k in keys if not data.get(k))
            unused = sorted(k for k in data if k != "_meta" and k not in keys)
            if cmd == "update" and code == sys.argv[2]:
                for k in missing:
                    data.setdefault(k, "")
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(data, fh, ensure_ascii=False, indent=2)
                    fh.write("\n")
            print(f"{app}/{code}: {len(keys) - len(missing)}/{len(keys)} traduites"
                  + (f", {len(unused)} inutilisées" if unused else ""))
            for k in missing[:200]:
                print("   manque :", k)
            missing_total += len(missing)
    return 1 if missing_total and cmd == "check" else 0


if __name__ == "__main__":
    sys.exit(main())
