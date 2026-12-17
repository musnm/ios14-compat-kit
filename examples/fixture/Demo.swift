import SwiftUI

/// A small view that exercises one API from each migration bucket, so a single
/// `--step` run shows exactly what changes and what does not. Used by CI.
///
/// Deliberately not compiled as part of any target: it is a fixture for the
/// tools, not library code.
struct Demo: View {
    @State private var showPicker = false
    @State private var selected: CompatPhotoItem?
    @State private var isFocused = false

    var body: some View {
        CompatNavigationStack {
            List {
                CompatLabeledContent("Deployment target", value: "14.0")

                Text("Foreground style")
                    .foregroundColor(.secondary)          // fs1 output

                // fs3: a gradient foreground is reported, never rewritten —
                // `.foregroundColor` cannot express it on iOS 14.
                Text("Gradient stays manual")
                    .foregroundStyle(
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
            .compatTask { _ = selected }
            .compatSwipeActions {
                CompatSwipeAction("Delete", systemImage: "trash", role: .destructive) {}
            }
        }
    }
}
