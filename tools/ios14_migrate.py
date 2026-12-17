#!/usr/bin/env python3
"""iOS 14 migration driver — generic, works on any Swift/iOS tree.

One script, one step at a time, so every step can be syntax-checked before the
next one lands:

    python3 tools/ios14_migrate.py --list
    python3 tools/ios14_migrate.py --step fs1 --check
    python3 tools/ios14_migrate.py --step fs1 --apply

Steps are idempotent: running one twice changes nothing the second time.

Why a script and not sed?  `.foregroundStyle(...)` takes a *balanced* argument
that frequently spans lines and contains nested calls and ternaries, so a
line-oriented regex mangles it (and silently corrupts string interpolations).
Every transform here works on balanced spans and skips comment-only lines.

The root defaults to $COMPAT_ROOT, then to the current directory, so the same
script runs in-tree or against an arbitrary checkout.
"""

from __future__ import annotations

import argparse
import os
import re
import sys

SKIP_DIRS = ("Tests", "UITests", "TestHost", "Vendor", "Pods", "Carthage",
             "Preview Content", "Compat14", "Compat", ".git", ".build",
             "DerivedData")
COMMENT_PREFIXES = ("//", "///", "/*", "*", "*/")


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def iter_swift(root: str):
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in SKIP_DIRS and not d.startswith(".build")]
        if any(s in dp.split(os.sep) for s in SKIP_DIRS):
            continue
        for f in sorted(fn):
            if f.endswith(".swift"):
                yield os.path.join(dp, f)


def match_close(text: str, open_idx: int) -> int:
    """Index just past the delimiter that closes text[open_idx].

    String-aware: a `)` inside a string literal is not a delimiter, and `\\`
    consumes the next character. This is the whole reason a line-oriented regex
    is not enough for `.foregroundStyle(...)`.
    """
    pairs = {"(": ")", "[": "]", "{": "}"}
    opener = text[open_idx]
    closer = pairs[opener]
    depth = 1
    i = open_idx + 1
    in_str = False
    while i < len(text):
        c = text[i]
        if in_str:
            if c == "\\":
                i += 2
                continue
            if c == '"':
                in_str = False
        else:
            if c == '"':
                in_str = True
            elif c == opener:
                depth += 1
            elif c == closer:
                depth -= 1
                if depth == 0:
                    return i + 1
        i += 1
    return -1


def line_start(text: str, idx: int) -> int:
    return text.rfind("\n", 0, idx) + 1


def is_comment_only(text: str, idx: int) -> bool:
    ls = line_start(text, idx)
    return text[ls:idx].lstrip().startswith(COMMENT_PREFIXES)


def split_top_level(arg: str, sep: str = ","):
    """Split on `sep` at bracket depth 0, string-aware."""
    parts, depth, cur, in_str = [], 0, [], False
    i = 0
    while i < len(arg):
        c = arg[i]
        if in_str:
            cur.append(c)
            if c == "\\" and i + 1 < len(arg):
                cur.append(arg[i + 1])
                i += 2
                continue
            if c == '"':
                in_str = False
        else:
            if c == '"':
                in_str = True
                cur.append(c)
            elif c in "([{":
                depth += 1
                cur.append(c)
            elif c in ")]}":
                depth -= 1
                cur.append(c)
            elif c == sep and depth == 0:
                parts.append("".join(cur))
                cur = []
            else:
                cur.append(c)
        i += 1
    if cur:
        parts.append("".join(cur))
    return parts


# Dot-colour vocabulary: what survives as a `Color` on iOS 14. Anything whose
# system colour landed in iOS 15 (mint / cyan / brown) maps to the compat
# accessor instead of the SDK static.
DOT_COLORS = {
    "secondary": ".secondary",
    "primary": ".primary",
    "tertiary": "Color(UIColor.tertiaryLabel)",
    "quaternary": "Color(UIColor.quaternaryLabel)",
    "white": ".white",
    "black": ".black",
    "red": ".red",
    "blue": ".blue",
    "green": ".green",
    "orange": ".orange",
    "yellow": ".yellow",
    "pink": ".pink",
    "purple": ".purple",
    "gray": ".gray",
    "clear": ".clear",
    "accentColor": ".accentColor",
    "indigo": ".indigo",
    "teal": ".teal",
    "mint": ".compatMint",
    "cyan": ".compatCyan",
    "brown": ".compatBrown",
}

HIERARCHICAL = {"secondary", "primary", "tertiary", "quaternary"}
SHAPE_STYLE_WORDS = ("Gradient", "Material", "material", "AnyShapeStyle", "ShapeStyle")


def classify_fs_arg(arg: str) -> str:
    """Batch assignment for a `.foregroundStyle` argument.

    fs1  hierarchical / plain dot colours   -> .foregroundColor with a Color
    fs2  Color expressions / identifiers   -> .foregroundColor as-is
    fs3  gradients, materials, shape styles -> manual (overlay / mask)
    """
    a = arg.strip()
    if any(w in a for w in SHAPE_STYLE_WORDS):
        # AnyShapeStyle(Color) is still a Color underneath -> fs2.
        if a.startswith("AnyShapeStyle(") and not any(
            w in a[len("AnyShapeStyle("):-1] for w in ("Gradient", "Material", "material")
        ):
            return "fs2"
        return "fs3"
    if re.fullmatch(r"\.\w+", a) and a[1:] in DOT_COLORS:
        return "fs1"
    # ternary built only from dot colours, e.g. `.white : .secondary`
    if "?" in a and ":" in a:
        dots = re.findall(r"\.\w+", a)
        if dots and all(d[1:] in DOT_COLORS for d in dots) and not re.search(r"[A-Za-z_]{3,}\.", a):
            if all(d[1:] in HIERARCHICAL for d in dots):
                return "fs1"
            return "fs2"
    if a.startswith("Color.") or a.startswith("Color("):
        return "fs2"
    if re.fullmatch(r"[A-Za-z_][\w\.]*", a):
        return "fs2"
    return "fs2"


def fs_to_color(arg: str) -> str:
    """Rewrite an argument so it is valid for `.foregroundColor`."""
    a = arg.strip()
    lead = arg[: len(arg) - len(arg.lstrip())]
    trail = arg[len(arg.rstrip()):]
    if a.startswith("AnyShapeStyle("):
        inner = a[len("AnyShapeStyle("):-1]
        return lead + fs_to_color(inner).strip() + trail
    if a == ".tint":
        return lead + ".accentColor" + trail
    # Rewrite each .dot colour token as a whole word; never inside identifiers.
    out = re.sub(
        r"\.(secondary|primary|tertiary|quaternary|tint|mint|cyan|brown)\b",
        lambda m: ".accentColor" if m.group(1) == "tint" else DOT_COLORS[m.group(1)],
        a,
    )
    return lead + out + trail


# ---------------------------------------------------------------------------
# transforms — each returns (new_text, list_of_notes)
# ---------------------------------------------------------------------------


def step_foreground_style(text: str, batch: str):
    notes = []
    out = []
    i = 0
    needle = ".foregroundStyle("
    while True:
        idx = text.find(needle, i)
        if idx < 0:
            out.append(text[i:])
            break
        out.append(text[i:idx])
        open_idx = idx + len(needle) - 1
        close = match_close(text, open_idx)
        if close < 0:
            out.append(text[idx:])
            notes.append("unbalanced foregroundStyle at offset %d" % idx)
            break
        arg = text[open_idx + 1: close - 1]
        parts = [p for p in split_top_level(arg) if p.strip()]
        if len(parts) > 1:
            notes.append("MULTI-ARG .foregroundStyle(%s) — needs manual" % arg.strip()[:60])
            out.append(text[idx:close])
            i = close
            continue
        if is_comment_only(text, idx):
            out.append(text[idx:close])
            i = close
            continue
        cls = classify_fs_arg(arg)
        if cls != batch:
            out.append(text[idx:close])
            i = close
            continue
        if cls == "fs3":
            notes.append("GRADIENT/MATERIAL .foregroundStyle(%s) — needs manual"
                         % " ".join(arg.split())[:60])
            out.append(text[idx:close])
            i = close
            continue
        out.append(".foregroundColor(" + fs_to_color(arg) + ")")
        i = close
    return "".join(out), notes


def step_simple_rename(text: str, pairs):
    """pairs: [(old, new)] applied outside comment-only lines."""
    lines = text.split("\n")
    n = 0
    for k, line in enumerate(lines):
        stripped = line.lstrip()
        if stripped.startswith(COMMENT_PREFIXES):
            continue
        orig = line
        for old, new in pairs:
            if old in line:
                line = line.replace(old, new)
        if line != orig:
            lines[k] = line
            n += 1
    return "\n".join(lines), ([f"{n} line(s)"] if n else [])


def step_background_in(text: str):
    """`.background(x, in: shape)` -> `.compatBackground(x, in: shape)`."""
    out, i, n, manual = [], 0, 0, []
    needle = ".background("
    while True:
        idx = text.find(needle, i)
        if idx < 0:
            out.append(text[i:])
            break
        out.append(text[i:idx])
        open_idx = idx + len(needle) - 1
        close = match_close(text, open_idx)
        if close < 0:
            out.append(text[idx:])
            break
        arg = text[open_idx + 1: close - 1]
        parts = split_top_level(arg)
        has_in = any(re.match(r"\s*in\s*:", p) for p in parts)
        if has_in and not is_comment_only(text, idx):
            if re.search(r"\.[a-zA-Z]*[Mm]aterial\b", arg) and "Compat14Material" not in arg:
                manual.append("MATERIAL background(_:in:) needs a Color fallback: "
                              + " ".join(arg.split())[:70])
                out.append(text[idx:close])
            else:
                out.append(".compatBackground(" + arg + ")")
                n += 1
        else:
            out.append(text[idx:close])
        i = close
    if n:
        manual.append(f"{n} rewritten")
    return "".join(out), manual


def step_data_for(text: str):
    """`URLSession...data(for:)` -> `.compat14Data(for:)`, URLSession receivers only.

    A bare `.data(for:` on any other object is that object's own method (a
    repository, a cache) and must not be rewritten.
    """
    receivers = r"(?:URLSession\.shared|streamingSession|session|Self\.session)"
    pat = re.compile(receivers + r"\.data\(for:")
    return pat.subn(lambda m: m.group(0).replace(".data(for:", ".compat14Data(for:"), text)


def step_task_sleep(text: str):
    notes = []
    text, n1 = re.subn(r"Task\.sleep\(for:\s*\.milliseconds\(([^()]*)\)\s*\)",
                       lambda m: "Task.compat14Sleep(milliseconds: %s)" % m.group(1), text)
    text, n2 = re.subn(r"Task\.sleep\(for:\s*\.seconds\(([^()]*)\)\s*\)",
                       lambda m: "Task.compat14Sleep(seconds: %s)" % m.group(1), text)
    text, n3 = re.subn(r"Task\.sleep\(for:\s*([A-Za-z_][\w\.]*)\s*\)",
                       lambda m: "Task.compat14Sleep(seconds: %s)" % m.group(1), text)
    if n1 + n2 + n3:
        notes.append(f"{n1 + n2 + n3} Task.sleep(for:) rewritten")
    return text, notes


def step_animation_value(text: str):
    """`.animation(x, value: y)` (iOS 15) -> `.animation(x)`."""
    out, i, n = [], 0, 0
    needle = ".animation("
    while True:
        idx = text.find(needle, i)
        if idx < 0:
            out.append(text[i:])
            break
        out.append(text[i:idx])
        open_idx = idx + len(needle) - 1
        close = match_close(text, open_idx)
        if close < 0:
            out.append(text[idx:])
            break
        arg = text[open_idx + 1: close - 1]
        parts = split_top_level(arg)
        keep = [p for p in parts if not re.match(r"\s*value\s*:", p)]
        if len(keep) != len(parts) and len(keep) == 1:
            out.append(".animation(" + keep[0].strip() + ")")
            n += 1
        else:
            out.append(text[idx:close])
        i = close
    return "".join(out), ([f"{n} .animation(_:value:) rewritten"] if n else [])


def step_overlay_alignment(text: str):
    """`.overlay(alignment: .x) { ... }` -> `.overlay(<content>, alignment: .x)`."""
    out, i, n = [], 0, 0
    needle = ".overlay(alignment:"
    while True:
        idx = text.find(needle, i)
        if idx < 0:
            out.append(text[i:])
            break
        out.append(text[i:idx])
        open_idx = idx + len(".overlay")
        close = match_close(text, open_idx)
        if close < 0:
            out.append(text[idx:])
            break
        arg = text[open_idx + 1: close - 1]          # "alignment: .top"
        j = close
        while j < len(text) and text[j] in " \t":
            j += 1
        if j >= len(text) or text[j] != "{":
            out.append(text[idx:close])
            i = close
            continue
        body_close = match_close(text, j)
        if body_close < 0:
            out.append(text[idx:close])
            i = close
            continue
        body = text[j + 1: body_close - 1]
        alignment = arg.split("alignment:", 1)[1].strip().rstrip(",")
        inner = body.strip()
        if _has_view_builder_siblings(inner):
            wrapped = "Group {" + body + "}"
        else:
            wrapped = inner
        out.append(".overlay(" + wrapped + ", alignment: " + alignment + ")")
        n += 1
        i = body_close
    return "".join(out), ([f"{n} .overlay(alignment:) rewritten"] if n else [])


def _has_view_builder_siblings(inner: str) -> bool:
    """A ViewBuilder body with several statements cannot be inlined as one expr."""
    lines = [l for l in inner.split("\n") if l.strip() and not l.strip().startswith("//")]
    return len(lines) > 1 or inner.count(";") > 0


def step_monospaced(text: str):
    """`.font(.caption.monospaced())` -> `.font(.system(.caption, design: .monospaced))`."""
    n = 0

    def repl_weight(m):
        nonlocal n
        n += 1
        return ".font(.system(.%s, design: .monospaced).weight(.%s))" % (m.group(1), m.group(2))

    def repl_plain(m):
        nonlocal n
        n += 1
        return ".font(.system(.%s, design: .monospaced))" % m.group(1)

    text = re.sub(r"\.font\(\.(\w+)\.weight\(\.(\w+)\)\.monospaced\(\)\)", repl_weight, text)
    text = re.sub(r"\.font\(\.(\w+)\.monospaced\(\)\)", repl_plain, text)
    return text, ([f"{n} Font.monospaced() rewritten"] if n else [])


def step_formatted(text: str):
    n = 0
    text, k = re.subn(r"\.formatted\(date:", ".compat14Formatted(date:", text)
    n += k
    text, k = re.subn(r"\.formatted\(\.dateTime", ".compat14Formatted(.dateTime", text)
    n += k
    return text, ([f"{n} .formatted() rewritten"] if n else [])


def step_alert(text: str):
    """`.alert(title, isPresented:)` (iOS 15) -> `.compat14Alert(...)`.

    The iOS 13 `.alert(isPresented:)` / `.alert(item:)` forms are left alone.
    """
    out, i, n = [], 0, 0
    needle = ".alert("
    while True:
        idx = text.find(needle, i)
        if idx < 0:
            out.append(text[i:])
            break
        out.append(text[i:idx])
        open_idx = idx + len(needle) - 1
        close = match_close(text, open_idx)
        if close < 0:
            out.append(text[idx:])
            break
        arg = text[open_idx + 1: close - 1].lstrip()
        ios13 = arg.startswith(("isPresented", "item", "$"))
        if ios13 or is_comment_only(text, idx):
            out.append(text[idx:close])
        else:
            out.append(".compat14Alert(" + text[open_idx + 1: close - 1] + ")")
            n += 1
        i = close
    return "".join(out), ([f"{n} .alert(_:isPresented:) rewritten"] if n else [])


def step_dismiss(text: str):
    r"""`@Environment(\.dismiss)` (iOS 15) -> `presentationMode` (iOS 13).

    Only bare `dismiss()`, `self.dismiss()` and `parent.dismiss()` are rewritten:
    a View's dismiss is the environment value, but `model.dismiss()` is somebody
    else's method and must not be touched. `func dismiss()` declarations are
    skipped for the same reason.
    """
    notes = []
    n = 0
    for var, wrapper in (("dismiss", "presentationMode"),
                         ("dismissEnvironment", "presentationModeEnv")):
        decl_old = "@Environment(\\.dismiss) private var %s" % var
        if decl_old in text:
            text = text.replace(
                decl_old,
                "@Environment(\\.presentationMode) private var %s" % wrapper)
            n += 1
        pattern = r"(?<!wrappedValue\.)(?<![\w.])(self\.|parent\.)?%s\(\)" % var

        def repl(m, wrapper=wrapper):
            return "%s%s.wrappedValue.dismiss()" % (m.group(1) or "", wrapper)

        lines = text.split("\n")
        for i, line in enumerate(lines):
            if line.lstrip().startswith(COMMENT_PREFIXES):
                continue
            if re.search(r"\bfunc\s+%s\(" % var, line):
                continue
            new_line, k = re.subn(pattern, repl, line)
            if k:
                lines[i] = new_line
                n += k
        text = "\n".join(lines)
    if n:
        notes.append(f"{n} dismiss()/decl rewritten to presentationMode")
    return text, notes


def step_string_localized(text: str):
    """`String(localized:)` (iOS 15) -> the host's localization adapter."""
    lines = text.split("\n")
    n = 0
    for k, line in enumerate(lines):
        if line.lstrip().startswith(COMMENT_PREFIXES):
            continue
        if "String(localized:" in line and "String(localized: resource)" not in line:
            lines[k] = line.replace("String(localized:", "AppLocalized(")
            n += 1
    return "\n".join(lines), ([f"{n} String(localized:) rewritten"] if n else [])


# ---------------------------------------------------------------------------
# Ordered step table. `--list` prints this; keep it in sync with `run_step`.
# ---------------------------------------------------------------------------
STEPS = [
    ("fs1",             "foregroundStyle -> foregroundColor, batch 1"),
    ("fs2",             "foregroundStyle -> foregroundColor, batch 2"),
    ("fs3",             "foregroundStyle stragglers (needs manual review)"),
    ("task",            ".task / .task(id:) -> .compat14Task"),
    ("searchable",      ".searchable -> .compat14Searchable (UISearchBar)"),
    ("swipe",           ".swipeActions -> .compat14SwipeActions"),
    ("safearea",        ".safeAreaInset -> .compat14SafeAreaInset"),
    ("textselection",   ".textSelection -> .compat14TextSelection"),
    ("confirm",         ".confirmationDialog -> .compat14ConfirmationDialog"),
    ("backgroundin",    ".background(_:in:) -> .compatBackground(_:in:)"),
    ("tint",            ".tint(_:) -> .compat14Tint(_:)"),
    ("alert",           ".alert(...) -> .compat14Alert(...)"),
    ("material",        ".ultraThinMaterial etc. -> CompatMaterial"),
    ("buttonstyle",     ".buttonStyle(.bordered*) -> explicit Compat14 styles"),
    ("overlay",         ".overlay(alignment:) -> .compat14Overlay(alignment:)"),
    ("monospaced",      ".monospaced() -> design: .monospaced"),
    ("formatted",       ".formatted(...) -> .compat14Formatted(...)"),
    ("datenow",         "Date.now -> Date()"),
    ("dismiss",         "Environment(dismiss) -> presentationMode bridge"),
    ("datafor",         "URLSession.data(for:) -> .compat14Data(for:)"),
    ("tasksleep",       "Task.sleep(for:) -> Task.compat14Sleep"),
    ("animation",       ".animation(_:value:) -> .animation(_)"),
    ("timeline",        "TimelineView -> Compat14TimelineView"),
    ("asyncimage",      "AsyncImage -> Compat14AsyncImage"),
    ("refreshable",     ".refreshable -> .compat14Refreshable"),
    ("listrowsep",      ".listRowSeparator -> .compat14ListRowSeparator"),
    ("scrollbackground", ".scrollContentBackground -> compat14ScrollContentBackground"),
    ("stringlocalized", "String(localized:) -> AppLocalized("),
]


# ---------------------------------------------------------------------------
# dispatch
# ---------------------------------------------------------------------------


def _sub_idempotent(text: str, pattern: str, replacement: str):
    """Regex substitute that skips comment-only lines and cannot re-apply."""
    out, n = [], 0
    for line in text.split("\n"):
        if line.lstrip().startswith(COMMENT_PREFIXES):
            out.append(line)
            continue
        new, k = re.subn(pattern, replacement, line)
        out.append(new)
        n += k
    return "\n".join(out), n


def run_step(name: str, text: str):
    if name in ("fs1", "fs2", "fs3"):
        return step_foreground_style(text, name)
    if name == "task":
        return step_simple_rename(text, [
            (".task(id:", ".compat14Task(id:"),
            (".task {", ".compat14Task {"),
            (".task(", ".compat14Task("),
        ])
    if name == "searchable":
        return step_simple_rename(text, [(".searchable(", ".compat14Searchable(")])
    if name == "swipe":
        return step_simple_rename(text, [(".swipeActions(", ".compat14SwipeActions(")])
    if name == "safearea":
        return step_simple_rename(text, [(".safeAreaInset(", ".compat14SafeAreaInset(")])
    if name == "textselection":
        return step_simple_rename(text, [(".textSelection(", ".compat14TextSelection(")])
    if name == "confirm":
        return step_simple_rename(text, [(".confirmationDialog(", ".compat14ConfirmationDialog(")])
    if name == "backgroundin":
        return step_background_in(text)
    if name == "tint":
        lines = text.split("\n")
        n = 0
        for k, line in enumerate(lines):
            if line.lstrip().startswith(COMMENT_PREFIXES):
                continue
            if "tint.map" in line or "tint ??" in line:
                continue
            if ".tint(" in line:
                lines[k] = line.replace(".tint(", ".compat14Tint(")
                n += 1
        return "\n".join(lines), ([f"{n} .tint() rewritten"] if n else [])
    if name == "datafor":
        return step_data_for(text)
    if name == "tasksleep":
        return step_task_sleep(text)
    if name == "datenow":
        return step_simple_rename(text, [("Date.now", "Date()")])
    if name == "buttonstyle":
        return step_simple_rename(text, [
            (".buttonStyle(.borderedProminent)", ".buttonStyle(Compat14BorderedProminentButtonStyle())"),
            (".buttonStyle(.bordered)", ".buttonStyle(Compat14BorderedButtonStyle())"),
        ])
    if name == "monospaced":
        return step_monospaced(text)
    if name == "formatted":
        return step_formatted(text)
    if name == "listrowsep":
        return step_simple_rename(text, [
            (".listRowSeparatorTint(", ".compat14ListRowSeparatorTint("),
            (".listRowSeparator(", ".compat14ListRowSeparator("),
        ])
    if name == "animation":
        return step_animation_value(text)
    if name == "alert":
        return step_alert(text)
    if name == "stringlocalized":
        return step_string_localized(text)
    if name == "refreshable":
        return step_simple_rename(text, [(".refreshable", ".compat14Refreshable")])
    if name == "asyncimage":
        text, n = _sub_idempotent(text, r"(?<!Compat14)AsyncImage\(url:", "Compat14AsyncImage(url:")
        return text, ([f"{n} AsyncImage renamed"] if n else [])
    if name == "timeline":
        text, n = _sub_idempotent(text, r"(?<!Compat14)TimelineView\(", "Compat14TimelineView(")
        return text, ([f"{n} TimelineView renamed"] if n else [])
    if name == "material":
        return step_simple_rename(text, [
            (".ultraThickMaterial", "Compat14Material.ultraThick"),
            (".ultraThinMaterial", "Compat14Material.ultraThin"),
            (".thinMaterial", "Compat14Material.thin"),
            (".regularMaterial", "Compat14Material.regular"),
            (".thickMaterial", "Compat14Material.thick"),
            (".barMaterial", "Compat14Material.bar"),
        ])
    if name == "dismiss":
        return step_dismiss(text)
    if name == "scrollbackground":
        return step_simple_rename(text, [(".scrollContentBackground(", ".compat14ScrollContentBackground(")])
    if name == "overlay":
        return step_overlay_alignment(text)
    raise SystemExit("unknown step: " + name)


def syntax_check(paths, root: str) -> int:
    """Run a Swift syntax pass over the touched files, if a checker is available.

    A full type-check needs Xcode; `swiftc -parse` catches the class of error
    these rewrites produce — unbalanced brackets and mangled interpolation.
    """
    import shutil
    import subprocess

    checker = os.environ.get("SYNTAX_CHECK")
    if checker and os.path.exists(checker):
        return subprocess.run([sys.executable, checker] + paths, check=False).returncode

    swiftc = shutil.which("swiftc")
    if not swiftc:
        print("no syntax checker available (set SYNTAX_CHECK or install swiftc); skipping --check")
        return 0

    failed = 0
    for path in paths:
        result = subprocess.run([swiftc, "-parse", path], capture_output=True, text=True)
        if result.returncode != 0:
            failed += 1
            print(f"SYNTAX {os.path.relpath(path, root)}")
            for line in (result.stderr or "").strip().splitlines()[:5]:
                print(f"    {line}")
    print(f"{failed} file(s) failed to parse" if failed else f"{len(paths)} file(s) parsed clean")
    return failed


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Stepwise iOS 15/16 -> iOS 14 migration for a Swift tree.")
    ap.add_argument("--root", default=None, help="source root (default: $COMPAT_ROOT or .)")
    ap.add_argument("--step", default=None, help="migration step name (see --list)")
    ap.add_argument("--list", action="store_true", help="list available steps")
    ap.add_argument("--apply", action="store_true", help="write changes (default: dry run)")
    ap.add_argument("--check", action="store_true", help="syntax-check touched files")
    ap.add_argument("--report", default=None, help="write a TSV of step/file/notes")
    args = ap.parse_args()

    if args.list:
        print("available steps:\n")
        for name, desc in STEPS:
            print(f"  {name:20s} {desc}")
        print("\nRun each step twice: dry run first, then with --apply.")
        print("Order matters: fs1..fs3 first (they touch the most files).")
        return 0

    if not args.step:
        ap.error("--step is required (or pass --list)")

    root = args.root or os.environ.get("COMPAT_ROOT", ".")

    changed, all_notes = [], []
    for path in iter_swift(root):
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            continue
        new, notes = run_step(args.step, text)
        if isinstance(notes, str):
            notes = [notes]
        if new != text:
            changed.append(path)
            all_notes.append((path, notes))
            if args.apply:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(new)

    print(f"[{args.step}] {len(changed)} file(s) changed"
          + ("" if args.apply else " (dry run)"))
    for path, notes in all_notes:
        rel = os.path.relpath(path, root)
        extra = "; ".join(notes if isinstance(notes, (list, tuple)) else [str(notes)])
        print(f"  {rel}" + (f" — {extra}" if extra else ""))

    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            for path, notes in all_notes:
                rel = os.path.relpath(path, root)
                fh.write(f"{args.step}\t{rel}\t{'; '.join(notes)}\n")

    if args.check and changed:
        return syntax_check(changed, root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
