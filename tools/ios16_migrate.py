#!/usr/bin/env python3
"""iOS 16 API -> shim migration (second half of the downgrade).

The iOS 15 surface is handled by tools/ios14_migrate.py. This one covers the
APIs that arrived with iOS 16 and are replaced by the Compat/ shims:

    python3 tools/ios16_migrate.py --step <name> [--apply]
    COMPAT_ROOT=/path/to/project python3 tools/ios16_migrate.py --step navstack

Steps (all idempotent, all skip comment-only lines):
  navstack   NavigationStack            -> CompatNavigationStack   (path: form left alone)
  labeled    LabeledContent             -> CompatLabeledContent
  detents    .presentationDetents(      -> .compatDetents(
  navdest    .navigationDestination(    -> .compatNavigationDestination(
  share      ShareLink(                 -> CompatShareLink(
  photos     .photosPicker(             -> .compatPhotoPicker(
  toolbar    .toolbarBackground(        -> .compatToolbarBackground(
  placements .topBarTrailing/.topBarLeading -> .compatTopBar*
  shapes     AnyShape / UnevenRoundedRectangle -> AnyShapeCompat / UnevenRoundedShape
  geometry   .onGeometryChange(         -> .compatOnGeometryChange(
  flowlayout FlowLayout(                -> CompatFlowLayout(

Note on `navstack`: `NavigationStack(path:)` is the programmatic form and cannot
be renamed blindly — the path binding has no direct iOS 14 equivalent, so the
call site needs a per-file decision (usually Compat14PathStack). Those sites are
guarded and left untouched by this step.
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

STEPS = [
    ("navstack",   "NavigationStack -> CompatNavigationStack (skips path: form)"),
    ("labeled",    "LabeledContent -> CompatLabeledContent"),
    ("detents",    ".presentationDetents -> .compatDetents"),
    ("navdest",    ".navigationDestination -> .compatNavigationDestination"),
    ("share",      "ShareLink -> CompatShareLink"),
    ("photos",     ".photosPicker -> .compatPhotoPicker"),
    ("toolbar",    ".toolbarBackground -> .compatToolbarBackground"),
    ("placements", ".topBarTrailing/.topBarLeading -> .compatTopBar*"),
    ("shapes",     "AnyShape/UnevenRoundedRectangle -> compat shapes"),
    ("geometry",   ".onGeometryChange -> .compatOnGeometryChange"),
    ("flowlayout", "FlowLayout -> CompatFlowLayout"),
]


def iter_swift(root):
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in SKIP_DIRS and not d.startswith(".build")]
        if any(s in dp.split(os.sep) for s in SKIP_DIRS):
            continue
        for f in sorted(fn):
            if f.endswith(".swift"):
                yield os.path.join(dp, f)


def sub_lines(text, pattern, repl, guard=None):
    """Per-line substitution, skipping comment-only lines and guard matches."""
    n = 0
    out = []
    for line in text.split("\n"):
        if line.lstrip().startswith(COMMENT):
            out.append(line)
            continue
        if guard and guard in line:
            out.append(line)
            continue
        new, k = re.subn(pattern, repl, line)
        n += k
        out.append(new)
    return "\n".join(out), n


def run(step, text):
    if step == "navstack":
        # `NavigationStack(path:)` keeps the real type (handled per file with an
        # availability split); everything else becomes the shim.
        return sub_lines(text, r"(?<![\w.])NavigationStack\s*\{", "CompatNavigationStack {",
                         guard="NavigationStack(path:")
    if step == "labeled":
        return sub_lines(text, r"(?<![\w.])LabeledContent\b", "CompatLabeledContent")
    if step == "detents":
        return sub_lines(text, r"\.presentationDetents\(", ".compatDetents(")
    if step == "navdest":
        return sub_lines(text, r"\.navigationDestination\(", ".compatNavigationDestination(")
    if step == "share":
        return sub_lines(text, r"(?<![\w.])ShareLink\(", "CompatShareLink(")
    if step == "photos":
        return sub_lines(text, r"\.photosPicker\(", ".compatPhotoPicker(")
    if step == "toolbar":
        return sub_lines(text, r"\.toolbarBackground\(", ".compatToolbarBackground(")
    if step == "placements":
        text, a = sub_lines(text, r"\.topBarTrailing\b", ".compatTopBarTrailing")
        text, b = sub_lines(text, r"\.topBarLeading\b", ".compatTopBarLeading")
        return text, a + b
    if step == "shapes":
        text, a = sub_lines(text, r"(?<![\w.])(?<!Any)AnyShape(?!Style)(?![\w])", "AnyShapeCompat")
        text, b = sub_lines(text, r"(?<![\w.])UnevenRoundedRectangle\(", "UnevenRoundedShape(")
        return text, a + b
    if step == "geometry":
        return sub_lines(text, r"\.onGeometryChange\(", ".compatOnGeometryChange(")
    if step == "flowlayout":
        return sub_lines(text, r"(?<![\w.])FlowLayout\(", "CompatFlowLayout(")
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
            print(f"  {name:12s} {desc}")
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
    for p, n in total[:20]:
        print(f"  {os.path.relpath(p, root)} — {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
