#!/usr/bin/env python3
"""iOS 14 audit: list every iOS 15+ API call site in a Swift tree.

    python3 tools/ios14_audit.py [ROOT]        # ROOT defaults to $COMPAT_ROOT or "."

Groups the result by the iOS version that introduced the API, so the output
doubles as the migration order. Call sites are counted per file, and every
pattern is a plain substring or regex — no Swift parsing, deliberately: the
audit must run before anything compiles.
"""
from __future__ import annotations

import os
import re
import sys

SKIP = ("Tests", "UITests", "TestHost", "Vendor", "Pods", "Carthage",
        "Preview Content", "Compat", "Compat14", ".build", "DerivedData")

# (label, ios_version, regex)
PATTERNS = [
    ("foregroundStyle",             "iOS 15", r"\.foregroundStyle\s*\("),
    ("task",                        "iOS 15", r"\.task\s*\{"),
    ("task(id:)",                   "iOS 15", r"\.task\s*\(\s*id\s*:"),
    ("searchable",                  "iOS 15", r"\.searchable\s*\("),
    ("AttributedString (type)",     "iOS 15", r"\bAttributedString\b"),
    ("textSelection",               "iOS 15", r"\.textSelection\s*\("),
    ("buttonStyle(.bordered)",      "iOS 15", r"\.buttonStyle\s*\(\s*\.(bordered|borderedProminent)"),
    ("background(_:in:)",           "iOS 15", r"\.background\s*\([^)]*,\s*in\s*:"),
    ("tint(",                       "iOS 15", r"\.tint\s*\("),
    ("confirmationDialog",          "iOS 15", r"\.confirmationDialog\s*\("),
    ("Date.formatted",              "iOS 15", r"\.formatted\s*\("),
    ("Font.monospaced()",           "iOS 16", r"\.monospaced\s*\(\s*\)"),
    ("safeAreaInset",               "iOS 15", r"\.safeAreaInset\s*\("),
    ("FocusState",                  "iOS 15", r"@FocusState\b"),
    ("URLSession.data(for:)",       "iOS 15", r"URLSession[^\n]*\.data\s*\(\s*(for|from)\s*:"),
    ("TimelineView",                "iOS 15", r"\bTimelineView\b"),
    ("AsyncImage",                  "iOS 15", r"\bAsyncImage\s*[({]"),
    ("refreshable",                 "iOS 15", r"\.refreshable\s*\{"),
    ("Task.sleep(for:)",            "iOS 16", r"Task\.sleep\s*\(\s*for\s*:"),
    ("Date.now",                    "iOS 15", r"\bDate\.now\b"),
    ("swipeActions",                "iOS 15", r"\.swipeActions\s*\("),
    ("Material",                    "iOS 15", r"\.(ultraThinMaterial|thinMaterial|regularMaterial|thickMaterial|ultraThickMaterial)\b"),
    (r"Environment(\.dismiss)",     "iOS 15", r"@Environment\s*\(\s*\\\.dismiss\s*\)"),
    ("alert(title, isPresented:)",  "iOS 15", r"\.alert\s*\([^)]*isPresented\s*:"),
    ("scrollContentBackground",     "iOS 16", r"\.scrollContentBackground\s*\("),
    ("String(localized:)",          "iOS 15", r"String\s*\(\s*localized\s*:"),
    ("fontWeight",                  "iOS 16", r"\.fontWeight\s*\("),
    ("symbolRenderingMode",         "iOS 15", r"\.symbolRenderingMode\s*\("),
    ("scrollIndicators",            "iOS 16", r"\.scrollIndicators\s*\("),
    ("overlay(alignment:)",         "iOS 15", r"\.overlay\s*\(\s*alignment\s*:"),
    ("animation(_:value:)",         "iOS 15", r"\.animation\s*\([^)]*,\s*value\s*:"),
    ("listRowSeparator",            "iOS 15", r"\.listRowSeparator\s*\("),
    ("dynamicTypeSize",             "iOS 15", r"\.dynamicTypeSize\s*\("),
    ("NavigationStack",             "iOS 16", r"\bNavigationStack\b"),
    ("LabeledContent",              "iOS 16", r"\bLabeledContent\b"),
    ("presentationDetents",         "iOS 16", r"\.presentationDetents\s*\("),
    ("navigationDestination",       "iOS 16", r"\.navigationDestination\s*\("),
    ("shareLink/ShareLink",         "iOS 16", r"\bShareLink\b"),
    ("photosPicker",                "iOS 16", r"\.photosPicker\s*\("),
    ("Transferable",                "iOS 16", r"\bTransferable\b"),
    ("toolbarBackground",           "iOS 16", r"\.toolbarBackground\s*\("),
    ("toolbar(.hidden)",            "iOS 16", r"\.toolbar\s*\(\s*\."),
    # iOS 17 — the three that usually kill a downgrade outright
    ("SwiftData (@Model)",          "iOS 17", r"(^|\s)@Model\b|\bimport SwiftData\b"),
    ("@Observable",                 "iOS 17", r"(^|\s)@Observable\b"),
    ("onChange(of:initial:)",       "iOS 17", r"\.onChange\s*\([^)]*initial\s*:"),
    ("scrollPosition",              "iOS 17", r"\.scrollPosition\s*\("),
]

FRAMEWORK_RE = re.compile(r"^\s*buildSettings\s*\{[^}]*IPHONEOS_DEPLOYMENT_TARGET\s*=\s*([0-9.]+)", re.M)


def iter_swift(root: str):
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in SKIP and not d.startswith(".")]
        if any(s in dp.split(os.sep) for s in SKIP):
            continue
        for f in sorted(fn):
            if f.endswith(".swift"):
                yield os.path.join(dp, f)


def main() -> int:
    root = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("COMPAT_ROOT", ".")
    if not os.path.isdir(root):
        print(f"not a directory: {root}", file=sys.stderr)
        return 2

    compiled = [(label, ver, re.compile(rx)) for label, ver, rx in PATTERNS]
    hits = {label: 0 for label, _, _ in PATTERNS}
    files = {label: set() for label, _, _ in PATTERNS}
    n_files = 0

    for path in iter_swift(root):
        try:
            text = open(path, encoding="utf8", errors="replace").read()
        except OSError:
            continue
        n_files += 1
        # Strip line comments so a doc comment mentioning an API is not a hit.
        code = "\n".join(
            line for line in text.splitlines()
            if not line.lstrip().startswith("//")
        )
        for label, _, rx in compiled:
            found = rx.findall(code)
            if found:
                hits[label] += len(found)
                files[label].add(path)

    print(f"{'API':32s} {'ios':8s} {'count':>6s}  files")
    print("-" * 62)
    for label, ver, _ in PATTERNS:
        print(f"{label:32s} {ver:8s} {hits[label]:6d}  {len(files[label])}")

    total = sum(hits.values())
    hard = sum(hits[l] for l, v, _ in PATTERNS if v == "iOS 17")
    print("-" * 62)
    print(f"{n_files} Swift files, {total} call sites, {hard} of them iOS 17")

    if hard:
        print("\nWARNING: iOS 17 APIs present (SwiftData / @Observable / scrollPosition).")
        print("These have no faithful iOS 14 shim — a downgrade needs a rewrite there,")
        print("not a rename. Evaluate before continuing:")

    return 0


if __name__ == "__main__":
    sys.exit(main())
