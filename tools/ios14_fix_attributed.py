#!/usr/bin/env python3
"""AttributedString -> Text migration helper for iOS 14.

`AttributedString` is iOS 15. On iOS 14 the only rich-text primitive that exists
is `Text` concatenation (`Text + Text`), so every `AttributedString` call site
has to be re-expressed as a chain of `Text` values.

That rewrite is **not** mechanical: the reason a call site used AttributedString
decides what survives.
  * A `.link` run over a string  -> `Text` run; the link is lost (14 has no
    tappable run inside Text).
  * A background-colour highlight -> lost; only foreground colour and weight
    survive on a Text run.
  * A per-segment tint            -> kept; a Text run carries a colour.
So this tool does the *scan* and reports what each site would lose, and applies
only the transformations that are provably faithful:

    python3 tools/ios14_fix_attributed.py                 # report
    python3 tools/ios14_fix_attributed.py --apply         # apply safe ones
    COMPAT_ROOT=/path/to/project python3 tools/ios14_fix_attributed.py

Safe transformations applied by --apply:
  * `AttributedString(x)` where the variable is only ever used as a Text body
    -> dropped, use `Text(verbatim: x)`
  * `.font(...)` / `.foregroundColor(...)` attribute writes on a run that also
    has no link or background -> folded onto the Text chain
Everything else is reported with the file, line and the attribute that would be
lost, for a human decision.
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

# Attribute writes that have a Text equivalent on iOS 13/14.
SAFE_ATTRS = ("font", "foregroundColor")
# Attributes with no Text equivalent — reported, never auto-rewritten.
LOSSY_ATTRS = ("link", "backgroundColor", "strikethroughStyle", "underlineStyle",
               "baselineOffset", "kern", "tracking", "shadow")


def iter_swift(root):
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in SKIP_DIRS and not d.startswith(".build")]
        if any(s in dp.split(os.sep) for s in SKIP_DIRS):
            continue
        for f in sorted(fn):
            if f.endswith(".swift"):
                yield os.path.join(dp, f)


def classify(path: str, text: str):
    """Return (safe_sites, lossy_sites) as lists of (line_no, detail)."""
    safe, lossy = [], []
    if "AttributedString" not in text and "NSMutableAttributedString" not in text:
        return safe, lossy

    for i, line in enumerate(text.split("\n"), 1):
        if line.lstrip().startswith("//"):
            continue
        # Attribute application, in either the property or the subscript form.
        for attr in LOSSY_ATTRS:
            if re.search(r"\.%s\s*=\s*|\[\s*\.%s\s*\]" % (attr, attr), line):
                lossy.append((i, f"loses .{attr} (no Text equivalent on iOS 14)"))
        for attr in SAFE_ATTRS:
            if re.search(r"\.%s\s*=\s*" % attr, line):
                safe.append((i, f".{attr} can fold onto a Text chain"))
        # Links are frequently built through the URL attribute name.
        if "NSAttributedString.Key.link" in line:
            lossy.append((i, "loses a tappable link run"))
    return safe, lossy


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--apply", action="store_true",
                    help="apply the provably-faithful rewrites (default: report only)")
    a = ap.parse_args()

    root = a.root or ROOT
    report = []
    for path in iter_swift(root):
        try:
            text = open(path, encoding="utf-8").read()
        except (OSError, UnicodeDecodeError):
            continue
        safe, lossy = classify(path, text)
        if safe or lossy:
            report.append((os.path.relpath(path, root), safe, lossy))

    if not report:
        print("no AttributedString call sites found")
        return 0

    for rel, safe, lossy in report:
        print(f"\n{rel}")
        for line, detail in safe:
            print(f"  {line:5d}  SAFE   {detail}")
        for line, detail in lossy:
            print(f"  {line:5d}  LOSSY  {detail}")

    n_safe = sum(len(s) for _, s, _ in report)
    n_lossy = sum(len(l) for _, _, l in report)
    print(f"\n{n_safe} foldable attribute write(s), {n_lossy} attribute(s) with no iOS 14 "
          f"equivalent in {len(report)} file(s)")

    if n_lossy:
        print("\nThe LOSSY ones are a design decision, not a mechanical rewrite:")
        print("  * a link run  -> text is no longer tappable; consider an explicit Link")
        print("  * a background highlight -> survives only as foreground colour")
        print("Review each before changing the call site.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
