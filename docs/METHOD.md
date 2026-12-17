# The iOS 14 downgrade, in order

Most "lower the deployment target" attempts fail for the same reason: they start
with a global find-and-replace, get 2000 compiler errors, and never finish. The
order below exists because each step makes the next one *smaller*, and because
the cheap steps are also the ones that tell you whether to stop.

---

## 0. Decide before you touch anything

Run the auditor first. It is read-only and takes seconds.

```sh
python3 tools/ios14_audit.py /path/to/project
```

Look at the iOS 17 bucket before anything else:

| Hit | Verdict |
|---|---|
| `SwiftData` / `import SwiftData` | **Stop.** No low-version equivalent exists. This is a persistence-layer rewrite, not a port |
| `@Observable` | **Stop and re-plan.** Only `ObservableObject` + `@Published` exists on 14. Every model type changes |
| `.scrollPosition(` | Manageable, but it usually means the scroll container needs hand-written offset tracking |
| `.onChange(of:initial:)` | Trivial: `.onChange(of:)` + a `@State` seed |

If the iOS 17 bucket is non-zero in a way that matters, the honest answer is
"this is a rewrite of the state layer" and you should price it as such. Don't
start and discover it at error 1500.

The iOS 15 and 16 buckets are the ones this kit exists for.

---

## 1. Lower the deployment target everywhere, at once

```sh
grep -rn 'IPHONEOS_DEPLOYMENT_TARGET' *.xcodeproj/project.pbxproj | sort -u
```

Set **every** configuration of every target to `14.0`. Missing one is not a
compile error — it is a link-time "building for iOS 14.0, but linking in object
file built for iOS 15.0" that points at the wrong place.

Then handle the Swift packages:

```sh
./tools/ios14_vendor_spm.sh
```

SwiftPM refuses to resolve a package that declares `.iOS(.v15)` at a 14.0 target.
Vendoring (rather than patching the manifest in place) keeps the checkout
auditable and lets you record the exact tag and commit you took.

**Embedded binary frameworks are a separate trap.** An `.xcframework` carries its
own `MinimumOSVersion`. Even if your project says 14.0, dyld refuses to load a
framework built for 15.6. Check every one:

```sh
for fw in YourApp.app/Frameworks/*.framework; do
  plutil -p "$fw/Info.plist" | grep -i minimumosversion
done
```

The only fixes are rebuilding that framework at 14.0, or compiling it out behind
a `#if` with a stub (see `shims/Compat14/Compat14VAD.swift` in the upstream tree
for the pattern: the stub's `init?()` always fails so the existing "feature
unavailable" error path runs unchanged).

---

## 2. Introduce the shims, then compile

```sh
cp -R shims/Compat shims/Compat14 YourApp/Shared/
```

Add both directories to the app target. Do **not** add them to test targets — a
shim that references `UIKit` will drag the whole UI stack into a unit-test bundle
that doesn't need it.

At this point the project should still be failing loudly. That is expected: the
shims define symbols, but no call site refers to them yet.

The rule that keeps this phase survivable: **the `@available` ladder lives inside
the shim, never at the call site.** A shim's body may branch on
`#available(iOS 15.0, *)`; the call site must stay a plain
`.compat14Foo(...)` that type-checks at 14.0.

---

## 3. Migrate in steps, because each step is a checkpoint

```sh
python3 tools/ios14_migrate.py --list
```

Order matters. `fs1..fs3` touch the most files, so they surface the most type
errors per minute of work — get them out of the way while the error list is
still comprehensible.

For each step:

```sh
python3 tools/ios14_migrate.py --step fs1 --check    # dry run + syntax check
python3 tools/ios14_migrate.py --step fs1 --apply
git commit -m "ios14: fs1"                           # one commit per step
xcodebuild -sdk iphoneos -configuration Release build
```

The commit-per-step is not ceremony. It is what lets you `git bisect` the first
day a shim's semantics turn out to be subtly wrong.

### Why the migrator works on balanced spans

`sed` cannot do this:

```swift
.foregroundStyle(
    isError ? Color.red : .secondary
)
```

and neither can a per-line regex, because the argument is balanced across lines.
Worse, a naive rewrite of `.foregroundStyle("\(name)")` corrupts the string
interpolation. `ios14_migrate.py` therefore has `match_close()`, a
string-aware bracket scanner, and its transforms operate on whole spans.

The `fs1/fs2/fs3` split exists for the same reason: a call site is classified by
*what it can become*, not by where it is.

- `fs1` — plain/hierarchical dot colours → `.foregroundColor(.red)`
- `fs2` — concrete `Color` expressions → `.foregroundColor(someColor)`
- `fs3` — gradients and materials → **reported, never rewritten**

`fs3` is where a mechanical tool would silently produce wrong pixels. A gradient
foreground cannot be expressed by `.foregroundColor`; the faithful rewrite is
`.foregroundColor(base).overlay(gradient.mask(glyph))`, which is a per-call-site
decision. `tools/ios14_fix_manual.py` is the assert-exactly-once table for those.

---

## 4. Handle the things that are judgement, not rename

These have no faithful automatic rewrite. Each needs one decision per site.

| API | What you lose | What to do |
|---|---|---|
| `.swipeActions` | whole interaction | `CompatSwipeActions` renders the same reveal on 14 |
| `.searchable` | the search bar | `Compat14Searchable` wraps `UISearchBar` |
| `.refreshable` | the pull gesture | attach a `UIRefreshControl` to the enclosing scroll view (see `Compat14RefreshHost`) |
| `@FocusState` | programmatic focus | UIKit first-responder BFS (see `Compat14FocusProbe`); it is a heuristic |
| ``.links on AttributedString` | tappable runs | `Text` runs, underlined but not tappable — or an explicit `Link` |
| `NavigationStack(path:)` | path-driven push | `Compat14PathStack`: keep the path as truth, drive one hidden `NavigationLink(isActive:)` |

That last one deserves emphasis. A plain `NavigationView` fallback **loses every
push**, because a path-driven app never calls `NavigationLink(destination:)`. The
shim keeps the path as the source of truth and maps it onto a hidden active link,
so system back and swipe-to-pop update the path the same way the stack would.

---

## 5. Verify on a device, not a simulator

Simulators lie about this specific port. The API differences that survive
compilation are usually device-only:

- `PHPickerViewController` presentation behaviour
- `UIRefreshControl` attaching to a SwiftUI `List` (it is a `UICollectionView`,
  and the parent-walk finds it — or doesn't)
- focus/responder ordering
- embedded framework min-version rejection by dyld

Checklist:

- [ ] Release build, zero `@available` warnings outside `shims/`
- [ ] `plutil -p YourApp.app/Info.plist | grep MinimumOSVersion` → 14.0
- [ ] every embedded framework's `MinimumOSVersion` ≤ 14.0
- [ ] photo picker, toolbar, fonts, alerts, share, pull-to-refresh by hand
- [ ] keyboard focus on the main input field
- [ ] one full navigation push + swipe back

---

## What this kit deliberately does not do

- **It does not make iOS 17-only architecture work on 14.** SwiftData and
  Observation are rewrites, and pretending otherwise wastes the most expensive
  week of the project.
- **It does not preserve pixel-identical chrome.** `toolbarBackground`, sheet
  detents, and material backgrounds degrade to system defaults on 14. That is a
  product decision about what "supported" means on the oldest OS, not a bug to
  chase.
- **It does not touch anything with a licence you don't control.** The upstream
  tree this was extracted from carried a GPL-2.0-or-later JIT helper; it is
  excluded here on purpose.
