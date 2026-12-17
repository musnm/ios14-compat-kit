#!/usr/bin/env python3
"""Assert-and-replace fix-ups for the cases a mechanical migrator cannot express.

A migrator rewrites patterns. Some call sites need a *judgement*: a gradient
foreground has to become an overlay + mask, a two-tone palette collapses to one
colour, an `AnyShapeStyle` ternary loses its wrapper. Those are per-file edits,
but doing them by hand is where silent corruption happens — a hand-pasted
replacement that matches zero times looks identical to one that already ran.

So each fix is an explicit (file, old, new) triple, and the script asserts that
`old` occurs **exactly once**. Anything else — zero (already applied, or the
code moved) or two-or-more (ambiguous target) — is reported and the file is left
untouched. A refactor upstream therefore breaks loudly instead of quietly.

Edit FIXES for your own tree, then:

    python3 tools/ios14_fix_manual.py --dry-run     # report only
    python3 tools/ios14_fix_manual.py               # apply
    COMPAT_ROOT=/path/to/project python3 tools/ios14_fix_manual.py

Exit code is the number of skipped entries (0 means everything applied).
"""
from __future__ import annotations

import argparse
import os
import sys

# ---------------------------------------------------------------------------
# Fix table. Paths are relative to COMPAT_ROOT.
#
# Each entry: (relative_path, old_text, new_text, note)
# `note` is printed with the result so the reasoning travels with the diff.
# ---------------------------------------------------------------------------
FIXES = [
    # EXAMPLE 1 — `AnyShapeStyle` wrapper in a ternary (iOS 15 type).
    # `AnyShapeStyle` exists only to erase a ShapeStyle, which is what a ternary
    # over different styles needs. With a single concrete style type the
    # wrapper is unnecessary and `.foregroundColor` accepts the ternary.
    (
        "Views/Example/InstanceView.swift",
        ".foregroundStyle(flag ? AnyShapeStyle(Color.red) : AnyShapeStyle(.secondary))",
        ".foregroundColor(flag ? Color.red : .secondary)",
        "AnyShapeStyle ternary -> concrete Color ternary",
    ),

    # EXAMPLE 2 — two-tone palette on a symbol (iOS 15 `.foregroundStyle(a, b)`).
    # iOS 14 has no multi-style foreground. The glyph keeps its primary colour;
    # the second tone is dropped because the chip background already supplies it.
    (
        "Views/Example/InputBar.swift",
        ".foregroundStyle(chipFg, chipBg)",
        ".foregroundColor(chipFg)",
        "two-tone palette -> single glyph colour (background already painted)",
    ),

    # EXAMPLE 3 — gradient as a foreground style (iOS 15).
    # iOS 14 cannot paint a gradient as a foreground style, so paint the
    # gradient as an overlay and mask it with the same glyph. Visually identical
    # to the iOS 15 original.
    (
        "Views/Example/GlyphView.swift",
        """                    .foregroundStyle(
                        LinearGradient(
                            colors: [Color(red: 0.72, green: 0.69, blue: 0.59),
                                     Color(red: 0.6, green: 0.6, blue: 0.55)],
                            startPoint: .topLeading,
                            endPoint: .bottomTrailing
                        )
                    )""",
        """                    .foregroundColor(Color(red: 0.72, green: 0.69, blue: 0.59))
                    .overlay(
                        LinearGradient(
                            colors: [Color(red: 0.72, green: 0.69, blue: 0.59),
                                     Color(red: 0.6, green: 0.6, blue: 0.55)],
                            startPoint: .topLeading,
                            endPoint: .bottomTrailing
                        )
                        .mask(
                            Image(systemName: "sparkles")
                                .font(.system(size: 18, weight: .semibold))
                        )
                    )""",
        "gradient foregroundStyle -> overlay + mask on the glyph",
    ),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.environ.get("COMPAT_ROOT", "."))
    ap.add_argument("--dry-run", action="store_true", help="report only, write nothing")
    args = ap.parse_args()

    root = args.root
    skipped = 0
    applied = 0

    for rel, old, new, note in FIXES:
        path = os.path.join(root, rel)
        if not os.path.isfile(path):
            print(f"SKIP {rel}: file not found")
            skipped += 1
            continue
        try:
            text = open(path, encoding="utf-8").read()
        except OSError as exc:
            print(f"SKIP {rel}: cannot read ({exc})")
            skipped += 1
            continue

        count = text.count(old)
        if count != 1:
            reason = "already applied / code moved" if count == 0 else "ambiguous target"
            print(f"SKIP {rel}: expected 1 occurrence, found {count} ({reason})")
            skipped += 1
            continue

        if args.dry_run:
            print(f"WOULD {rel}: {note}")
            applied += 1
            continue

        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text.replace(old, new, 1))
        print(f"OK   {rel}: {note}")
        applied += 1

    verb = "would apply" if args.dry_run else "applied"
    print(f"\n{verb} {applied}, skipped {skipped}")
    return skipped


if __name__ == "__main__":
    sys.exit(main())
