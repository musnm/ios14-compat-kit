#!/usr/bin/env python3
"""Extract user-visible string literals from SwiftUI call sites.

Reports which keys lack an entry in a String Catalog, and which entries have no
translation for a given language.

    python3 tools/scan_strings.py [DIR ...]                # scan dirs
    COMPAT_ROOT=/path/to/project python3 tools/scan_strings.py
    CATALOG=/path/to/Localizable.xcstrings python3 tools/scan_strings.py

With no argument it scans $COMPAT_ROOT (default "."). The catalog is optional:
without it the script still lists every distinct key and where it occurs, which
is enough to decide what to localize.
"""
import collections
import json
import os
import re
import sys

LANG = os.environ.get("CATALOG_LANG", "zh-Hans")

# Call sites whose first string literal is a LocalizedStringKey.
PATTERNS = [
    r'\bText\("((?:[^"\\]|\\.)*)"',
    r'\bSection\("((?:[^"\\]|\\.)*)"',
    r'\bnavigationTitle\("((?:[^"\\]|\\.)*)"',
    r'\bButton\("((?:[^"\\]|\\.)*)"',
    r'\bLabel\("((?:[^"\\]|\\.)*)"\s*,',
    r'\bToggle\("((?:[^"\\]|\\.)*)"\s*,',
    r'\bPicker\("((?:[^"\\]|\\.)*)"\s*,',
    r'\.alert\("((?:[^"\\]|\\.)*)"',
    r'\.confirmationDialog\("((?:[^"\\]|\\.)*)"',
    r'\bTextField\("((?:[^"\\]|\\.)*)"',
    r'\bStepper\("((?:[^"\\]|\\.)*)"',
    r'\bSecureField\("((?:[^"\\]|\\.)*)"',
    r'\bLink\("((?:[^"\\]|\\.)*)"',
    r'\bSection\s*\(\s*header:\s*Text\("((?:[^"\\]|\\.)*)"',
]


def sweep(files):
    out = collections.defaultdict(list)  # key -> [(file, line)]
    pats = [re.compile(p) for p in PATTERNS]
    for f in files:
        try:
            lines = open(f, encoding="utf-8").read().splitlines()
        except Exception:
            continue
        for i, line in enumerate(lines, 1):
            if line.lstrip().startswith("//"):
                continue
            for p in pats:
                for m in p.finditer(line):
                    k = m.group(1)
                    if not k.strip():
                        continue
                    if "\\(" in k:      # interpolation: not a static key
                        continue
                    out[k].append((f, i))
    return out


def main() -> int:
    root = os.environ.get("COMPAT_ROOT", ".")
    targets = sys.argv[1:] or [root]

    files = []
    for t in targets:
        if os.path.isfile(t):
            files.append(t)
        else:
            for dp, dn, fn in os.walk(t):
                dn[:] = [d for d in dn if d not in (".build", "DerivedData", "Pods")]
                files += [os.path.join(dp, x) for x in fn if x.endswith(".swift")]

    keys = sweep(files)
    print(f"files={len(files)} distinct keys={len(keys)}")

    catalog = os.environ.get("CATALOG")
    if not catalog:
        for k in sorted(keys):
            first = keys[k][0]
            print(f"{k!r}  <- {first[0]}:{first[1]}  ({len(keys[k])})")
        print("\n(no CATALOG set — listing keys only)")
        return 0

    cat = json.load(open(catalog))
    strings = cat.get("strings", {})
    missing, untranslated = [], []
    for k, locs in sorted(keys.items()):
        entry = strings.get(k)
        if entry is None:
            missing.append((k, locs))
            continue
        value = ((entry.get("localizations") or {}).get(LANG) or {})
        if not (value.get("stringUnit") or {}).get("value"):
            untranslated.append((k, locs))

    print(f"missing_entry={len(missing)} no_{LANG}={len(untranslated)}"
          f" ok={len(keys) - len(missing) - len(untranslated)}")
    print(f"\n=== MISSING ENTRY (no catalog key) ===")
    for k, locs in missing:
        print(f"{k!r}  <- {locs[0][0]}:{locs[0][1]}  ({len(locs)})")
    print(f"\n=== PRESENT BUT NO {LANG} ===")
    for k, locs in untranslated:
        print(f"{k!r}  <- {locs[0][0]}:{locs[0][1]}  ({len(locs)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
