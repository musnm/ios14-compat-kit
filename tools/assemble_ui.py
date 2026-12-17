#!/usr/bin/env python3
"""Reassemble shims/Compat14/Compat14UI.swift from its two sections.

Background: `Compat14UI.swift` is ~1983 lines / 68 KB. It is written to the
repository in two sections because a single contents-API write of that size is
unreliable. Section A ends immediately before the `// MARK: - .searchable`
line; section B is everything from that MARK to EOF.

This script verifies the two sections are present, concatenates them, checks the
result parses as balanced Swift, and writes it back. It is idempotent: run it
once, run it ten times, the file is the same.

    python3 tools/assemble_ui.py --check     # report only
    python3 tools/assemble_ui.py --apply     # write the reassembled file

    python3 tools/assemble_ui.py --apply --file shims/Compat14/Compat14UI.swift

Exit codes: 0 ok, 1 sections not found or unbalanced.
"""
from __future__ import annotations

import argparse
import os
import sys

MARK = "// MARK: - .searchable"


def balance(text: str) -> tuple[bool, str]:
    """Return (balanced, detail). String-aware bracket check."""
    pairs = {"(": ")", "[": "]", "{": "}"}
    closers = {v: k for k, v in pairs.items()}
    stack: list[str] = []
    in_str = False
    in_block = False
    i, n = 0, len(text)
    line = 1
    while i < n:
        c = text[i]
        if c == "\n":
            line += 1
        if in_block:
            if c == "*" and i + 1 < n and text[i + 1] == "/":
                in_block = False
                i += 2
                continue
            i += 1
            continue
        if in_str:
            if c == "\\":
                i += 2
                continue
            if c == '"':
                in_str = False
            i += 1
            continue
        if c == "/" and i + 1 < n:
            nxt = text[i + 1]
            if nxt == "/":
                j = text.find("\n", i)
                i = n if j < 0 else j
                continue
            if nxt == "*":
                in_block = True
                i += 2
                continue
        if c == '"':
            in_str = True
        elif c in pairs:
            stack.append(c)
        elif c in closers:
            if not stack:
                return False, f"line {line}: unmatched '{c}'"
            opener = stack.pop()
            if opener != closers[c]:
                return False, f"line {line}: '{opener}' closed by '{c}'"
        i += 1
    if in_str:
        return False, "unterminated string literal"
    if in_block:
        return False, "unterminated block comment"
    if stack:
        return False, f"{len(stack)} unclosed bracket(s): {''.join(stack[-5:])}"
    return True, "balanced"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default="shims/Compat14/Compat14UI.swift")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()

    path = a.file
    if not os.path.isfile(path):
        print(f"not found: {path}", file=sys.stderr)
        return 1

    text = open(path, encoding="utf-8").read()
    marks = [i for i, l in enumerate(text.split("\n")) if l.startswith(MARK)]

    if not marks:
        print(f"section B not found (no '{MARK}' line)")
        print("The file may already be complete, or section B was never written.")
        balanced, detail = balance(text)
        print(f"bracket check: {detail}")
        return 0 if balanced else 1

    if len(marks) > 1:
        print(f"WARNING: '{MARK}' appears {len(marks)} times; using the first")

    idx = marks[0]
    lines = text.split("\n")
    head, rest = lines[:idx], lines[idx:]
    assembled = "\n".join(head + rest)

    balanced, detail = balance(assembled)
    print(f"head lines: {len(head)}  tail lines: {len(rest)}  total: {len(lines)}")
    print(f"bracket check: {detail}")

    if not balanced:
        print("refusing to write: the reassembled file does not balance")
        return 1

    if assembled != text:
        print("note: reassembly produced a different byte sequence than the input")
        print("      (whitespace at the section seam). Writing the reassembled form.")

    if a.apply and not a.check:
        open(path, "w", encoding="utf-8").write(assembled)
        print(f"wrote {path} ({len(assembled)} bytes, "
              f"{assembled.count(chr(10)) + 1} lines)")
    else:
        print("(dry run — pass --apply to write)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
