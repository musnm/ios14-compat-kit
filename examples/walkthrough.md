# Examples

Two things live here:

- `fixture/` — a handful of SwiftUI call sites that exercise the migrator and
  the shims. Used by CI to prove the tools still work.
- `walkthrough.md` — what happens to that fixture at each step.

---

## fixture/Sources/Demo.swift

A deliberately small view that uses one API from each migration bucket, so a
single `--step` run shows exactly what changes and what does not.

```swift
import SwiftUI

struct Demo: View {
    @State private var showPicker = false
    @State private var selected: CompatPhotoItem?
    @State private var isFocused = false

    var body: some View {
        CompatNavigationStack {
            List {
                CompatLabeledContent("Deployment target", value: "14.0")

                Text("Foreground style")
                    .foregroundStyle(.secondary)          // fs1: plain dot colour

                Text("Gradient stays manual")
                    .foregroundStyle(                       // fs3: reported, not rewritten
                        LinearGradient(colors: [.orange, .red],
                                       startPoint: .leading,
                                       endPoint: .trailing)
                    )

                TextField("Name", text: .constant(""))
                    .compat14Focused($isFocused)

                Text("Monospaced")
                    .font(.system(.caption, design: .monospaced))

                Button("Pick a photo") { showPicker = true }
            }
            .compatPhotoPicker(isPresented: $showPicker, selection: $selected)
            .compatDetents([.medium, .large])
            .compatToolbar(.hidden, for: .navigationBar)
            .compatRefreshable { try? await Task.compat14Sleep(seconds: 0.3) }
            .compatTask { /* runs on appear, cancels on disappear */ }
            .compatSwipeActions {
                CompatSwipeAction("Delete", systemImage: "trash", role: .destructive) {}
            }
        }
    }
}
```

---

## walkthrough.md

### Before any tool runs

```sh
$ python3 tools/ios14_audit.py fixture/
API                              ios       count  files
--------------------------------------------------------------
foregroundStyle                  iOS 15        2      1
Font.monospaced()                iOS 16        0      0
NavigationStack                  iOS 16        1      1
LabeledContent                   iOS 16        1      1
photosPicker                     iOS 16        1      1
...
2 Swift files, 8 call sites, 0 of them iOS 17
```

The last line is the one that matters: **0 iOS 17**. If it were non-zero on
`SwiftData` or `@Observable`, the rest of this walkthrough would be the wrong
plan.

### Step: fs1

```sh
$ python3 tools/ios14_migrate.py --root fixture --step fs1
[fs1] 1 file(s) changed (dry run)
  Sources/Demo.swift — 1 line(s)
```

Only the `.foregroundStyle(.secondary)` changed:

```diff
-                    .foregroundStyle(.secondary)          // fs1: plain dot colour
+                    .foregroundColor(.secondary)          // fs1: plain dot colour
```

The gradient is untouched — it is classified `fs3` and reported, because a
gradient foreground has no `.foregroundColor` equivalent. The faithful rewrite
is an overlay masked by the glyph, which is a per-site decision.

### Step: monospaced

```sh
$ python3 tools/ios14_migrate.py --root fixture --step monospaced
[monospaced] 0 file(s) changed (dry run)
```

Nothing to do: this fixture already writes the iOS 13 form
`.font(.system(.caption, design: .monospaced))`. If it had been written as
`.font(.caption.monospaced())`, the step would rewrite it.

This is the property that makes the migrator safe to re-run: **a step that has
already been applied reports zero changes.** That is also what CI asserts.

### Step: geometry (iOS 16 half)

```sh
$ python3 tools/ios16_migrate.py --step labeled
[labeled] 1 file(s), 1 site(s) (dry run)
  Sources/Demo.swift — 1
```

(`CompatLabeledContent` in the fixture is already migrated by hand in this
example; the run above is what it would have done.)

---

## Why the fixture is small

A migrator's failure modes are invisible on a big tree — 2000 changed files all
look "changed". They are obvious on three. The fixture exists so that a
regression in `match_close()` or the `fs` classifier shows up as one wrong line
in CI, not as a corrupted corpus you notice two days later.
