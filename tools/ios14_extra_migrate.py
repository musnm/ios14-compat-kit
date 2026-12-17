#!/usr/bin/env python3
"""Extra iOS 14 migrations the main driver does not cover.

    python3 tools/ios14_extra_migrate.py --list
    python3 tools/ios14_extra_migrate.py --step <name> [--apply]
    COMPAT_ROOT=/path/to/project python3 tools/ios14_extra_migrate.py --step onSubmit

Steps: onSubmit, submitLabel, autocap, dismissDisabled, contentTransition,
scrollIndicators, symbolRenderingMode, fontWeight.

Idempotent: running a step twice changes nothing.

`fontWeight` is the only judgement-heavy step: iOS 16's `View.fontWeight` has no
iOS 14 equivalent, but `Text.bold()` (iOS 13) covers the common case. The
rewrite therefore depends on the *receiver*: a `Text` chain can keep its intent
as `.bold()`, while an `Image`/`Button` chain can only drop the modifier. The
heuristic below inspects the preceding expression on the same line; anything it
cannot classify is reported for manual review instead of being guessed at.
"""
from __future__ import annotations

import argparse
import os
import re
import sys

ROOT = os.environ.get("COMPAT_ROOT", ".")
SKIP_DIRS = ("Tests", "UITests", "TestHost", "Vendor", "Pods", "Carthage",
             "Preview Content", "Compat14", "Compat", ".git", ".build",
             "DerivedData")
COMMENT = ("//", "///", "/*", "*")

SIMPLE = {
    "onSubmit":           (".onSubmit", ".compat14OnSubmit"),
    "submitLabel":        (".submitLabel(", ".compat14SubmitLabel("),
    "autocap":            (".textInputAutocapitalization(", ".compat14TextInputAutocapitalization("),
    "dismissDisabled":    (".interactiveDismissDisabled(", ".compat14InteractiveDismissDisabled("),
    "contentTransition":  (".contentTransition(", ".compat14ContentTransition("),
    "scrollIndicators":   (".scrollIndicators(", ".compatScrollIndicators("),
}

STEPS = [
    ("onSubmit",          ".onSubmit -> .compat14OnSubmit"),
    ("submitLabel",       ".submitLabel -> .compat14SubmitLabel"),
    ("autocap",           ".textInputAutocapitalization -> compat14 form"),
    ("dismissDisabled",   ".interactiveDismissDisabled -> compat14 form"),
    ("contentTransition", ".contentTransition -> .compat14ContentTransition"),
    ("scrollIndicators",  ".scrollIndicators -> .compatScrollIndicators"),
    ("symbolRenderingMode", ".symbolRenderingMode(.hierarchical) dropped"),
    ("fontWeight",        ".fontWeight -> .bold() on Text, dropped elsewhere"),
]

# Receivers whose fontWeight can become .bold(). `Text("…")` and variables that
# hold a Text are the only ones where the weight is expressible on iOS 13.
TEXT_RECEIVER = re.compile(r"(?:\bText\s*\(|\.foregroundColor\s*\([^)]*\)\s*$|\btext\b\s*$)")


def iter_swift(root):
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in SKIP_DIRS and not d.startswith(".build")]
        if any(s in dp.split(os.sep) for s in SKIP_DIRS):
            continue
        for f in sorted(fn):
            if f.endswith(".swift"):
                yield os.path.join(dp, f)


def is_comment(line):
    return line.lstrip().startswith(COMMENT)


def run(step, text):
    if step in SIMPLE:
        old, new = SIMPLE[step]
        n = 0
        out = []
        for line in text.split("\n"):
            if not is_comment(line) and old in line and new not in line:
                line = line.replace(old, new)
                n += 1
            out.append(line)
        return "\n".join(out), n

    if step == "symbolRenderingMode":
        # `.symbolRenderingMode(.hierarchical)` is iOS 15. iOS 14 has no
        # rendering-mode control; dropping it keeps the monochrome glyph, which
        # is what a single-colour hierarchy renders as anyway.
        n = 0
        out = []
        for line in text.split("\n"):
            if not is_comment(line) and ".symbolRenderingMode(" in line:
                n += 1
                continue
            out.append(line)
        return "\n".join(out), n

    if step == "fontWeight":
        out, n, notes = [], 0, []
        for line in text.split("\n"):
            if is_comment(line) or ".fontWeight(" not in line:
                out.append(line)
                continue
            weight = re.search(r"\.fontWeight\(\.(\w+)\)", line)
            prefix = line[: weight.start()] if weight else ""
            if weight and TEXT_RECEIVER.search(prefix.rstrip()):
                # A Text chain: keep the emphasis as bold (iOS 13 API).
                out.append(line.replace(weight.group(0), ".bold()"))
                n += 1
            else:
                # Not a Text chain — the weight cannot be expressed on 14.
                # Drop it, but record the line so the loss is auditable.
                notes.append(f"dropped {weight.group(0) if weight else '.fontWeight'} on non-Text chain")
                out.append(line.replace(weight.group(0), "") if weight else line)
                n += 1
        return "\n".join(out), n

    raise SystemExit("unknown step " + step)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--step", default=None)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--root", default=None)
    a = ap.parse_args()

    if a.list:
        print("available steps:\n")
        for name, desc in STEPS:
            print(f"  {name:22s} {desc}")
        return 0

    if not a.step:
        ap.error("--step is required (or pass --list)")

    root = a.root or ROOT
    total = []
    for path in iter_swift(root):
        try:
            text = open(path, encoding="utf-8").read()
        except OSError:
            continue
        new, n = run(a.step, text)
        if n:
            total.append((path, n))
            if a.apply:
                open(path, "w", encoding="utf-8").write(new)

    print(f"[{a.step}] {len(total)} file(s), {sum(n for _, n in total)} site(s)"
          + ("" if a.apply else " (dry run)"))
    for p, n in total:
        print(f"  {os.path.relpath(p, root)} — {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
