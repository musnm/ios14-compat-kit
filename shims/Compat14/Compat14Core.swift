//
//  Compat14Core.swift
//  ios14-compat-kit — part 1: non-UI primitives.
//
//  WHY THIS FILE EXISTS
//  A modern Swift app is written against an iOS 15/16/17 API surface. Lowering
//  the deployment target to 14.0 turns every unguarded use of a newer symbol
//  into a compile error. Everything in this directory is a *source-compatible*
//  replacement: call sites keep their shape, only the symbol name gains a
//  `compat14` prefix (or is rewritten by tools/ios14_migrate.py where a rename
//  cannot express the change).
//
//  RULES FOR THIS DIRECTORY
//  * Only iOS 13/14 API may be used inside these files.
//  * Never annotate anything with @available(iOS 15+) — the whole point is that
//    these symbols exist on 14.
//  * Do not shadow SDK names (no `struct AttributedString`). Prefix instead.
//
//  Coverage: URLSession async + streaming bytes, Task.sleep(for:), Date
//  formatting, Font.monospaced, @FocusState bridge, text selection no-op,
//  String.LocalizationValue, WKWebView async JS, Locale language code, async
//  notifications, key window, Decimal formatting, AVAsset metadata,
//  Publisher.values.
//

import Foundation
import Combine
import SwiftUI
import UIKit
import AVFoundation
import WebKit

// MARK: - URLSession async data (iOS 15 `data(for:)` / `data(from:)`)
//
// `try await URLSession.shared.data(for:)` is the single most common iOS 15
// call site in a networking app. Rewritten by tools/ios14_migrate.py to
// `compat14Data(for:)`.
//
// Cancellation is propagated: cancelling the surrounding Task cancels the
// underlying URLSessionTask, which is what the iOS 15 implementation does.

/// Mutable box used to hand the task from the operation closure to `onCancel`.
/// (`withTaskCancellationHandler` runs `onCancel` concurrently, so the task must
/// be reachable from both sides.)
final class Compat14TaskBox<T>: @unchecked Sendable {
    private let lock = NSLock()
    private var _value: T?
    var value: T? {
        get { lock.lock(); defer { lock.unlock() }; return _value }
        set { lock.lock(); _value = newValue; lock.unlock() }
    }
}

extension URLSession {
    /// `URLSession.data(for:)` for iOS 14. The `delegate:` parameter of the iOS 15
    /// API is intentionally absent: `URLSessionTaskDelegate` is itself an iOS 15
    /// type and no call site passes one.
    func compat14Data(for request: URLRequest) async throws -> (Data, URLResponse) {
        let box = Compat14TaskBox<URLSessionDataTask>()
        return try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { (cont: CheckedContinuation<(Data, URLResponse), Error>) in
                let task = self.dataTask(with: request) { data, response, error in
                    if let error = error {
                        cont.resume(throwing: error)
                        return
                    }
                    guard let data = data, let response = response else {
                        cont.resume(throwing: URLError(.badServerResponse))
                        return
                    }
                    cont.resume(returning: (data, response))
                }
                box.value = task
                task.resume()
            }
        } onCancel: {
            box.value?.cancel()
        }
    }

    /// `URLSession.data(from:)` for iOS 14.
    func compat14Data(from url: URL) async throws -> (Data, URLResponse) {
        try await compat14Data(for: URLRequest(url: url))
    }
}

// MARK: - Task.sleep(for: Duration) — Duration itself is iOS 16.
//
// Call sites used `.seconds(x)` / `.milliseconds(x)`. Migration rewrites
//   Task.sleep(for: .milliseconds(250)) -> Task.compat14Sleep(milliseconds: 250)
//   Task.sleep(for: Self.debounce)      -> Task.compat14Sleep(seconds: Self.debounce)
// where the stored `Duration` constant becomes a `Double` of seconds.

extension Task where Success == Never, Failure == Never {
    static func compat14Sleep(seconds: Double) async throws {
        guard seconds > 0 else { return }
        try await Task.sleep(nanoseconds: UInt64(seconds * 1_000_000_000))
    }

    static func compat14Sleep(milliseconds: Double) async throws {
        try await compat14Sleep(seconds: milliseconds / 1000.0)
    }
}

// MARK: - Date.now — iOS 15 static property.

extension Date {
    /// Replacement for `Date.now` at the call sites that used it.
    static var compat14Now: Date { Date() }
}

// MARK: - Date.formatted(...) — FormatStyle is iOS 15.
//
// The call sites only asked for human-readable date/time strings, so the compat
// layer exposes the same call shape backed by DateFormatter. The enums mirror
// the SDK spellings (`.abbreviated`, `.shortened`, ...) so the migration is a
// pure rename:
//   .formatted(date: .abbreviated, time: .shortened)
//     -> .compat14Formatted(date: .abbreviated, time: .shortened)

enum Compat14DateStyle {
    case none, short, medium, long, full, abbreviated, numeric, omitted

    var formatterStyle: DateFormatter.Style {
        switch self {
        case .none, .omitted: return .none
        case .short: return .short
        case .medium: return .medium
        case .long: return .long
        case .full: return .full
        case .abbreviated: return .medium   // closest: "Oct 25, 2026"
        case .numeric: return .short        // closest: "10/25/26"
        }
    }
}

enum Compat14TimeStyle {
    case none, short, medium, long, full, standard, shortened, omitted

    var formatterStyle: DateFormatter.Style {
        switch self {
        case .none, .omitted: return .none
        case .short: return .short
        case .medium: return .medium
        case .long: return .long
        case .full: return .full
        case .standard: return .medium
        case .shortened: return .short
        }
    }
}

enum Compat14FormatStyle {
    case dateTime, time, hourMinute, hourMinuteSecond
}

extension Date {
    func compat14Formatted(date: Compat14DateStyle, time: Compat14TimeStyle) -> String {
        let df = DateFormatter()
        df.dateStyle = date.formatterStyle
        df.timeStyle = time.formatterStyle
        if df.dateStyle == .none && df.timeStyle == .none { return "" }
        return df.string(from: self)
    }

    func compat14Formatted(_ style: Compat14FormatStyle) -> String {
        let df = DateFormatter()
        switch style {
        case .dateTime:
            df.dateStyle = .medium
            df.timeStyle = .short
        case .time:
            df.dateStyle = .none
            df.timeStyle = .medium
        case .hourMinute:
            df.dateFormat = "HH:mm"
        case .hourMinuteSecond:
            df.dateFormat = "HH:mm:ss"
        }
        return df.string(from: self)
    }
}

// MARK: - Font.monospaced() — iOS 16.
//
// `Font` cannot be introspected, so no shim can transform an arbitrary Font.
// Migration rewrites the (uniform) call shape instead:
//   .font(.caption.monospaced())  -> .font(.system(.caption, design: .monospaced))
//   .font(.caption2.weight(.bold).monospaced())
//     -> .font(.system(.caption2, design: .monospaced).weight(.bold))
// The helper below covers the remaining "monospaced variant of a Text style"
// cases where the source style is known at the call site.

extension Font {
    static func compat14Monospaced(_ style: Font.TextStyle, weight: Font.Weight? = nil) -> Font {
        let base = Font.system(style, design: .monospaced)
        return weight.map { base.weight($0) } ?? base
    }
}

// MARK: - .textSelection(.enabled) — iOS 15.
//
// iOS 14 has no SwiftUI text selection at all. A markdown renderer usually has
// its own UIKit selection path, so dropping the modifier only loses selection on
// plain `Text` labels. The no-op keeps the call site compiling and documents the
// loss in one place.

extension View {
    func compatTextSelection(_ enabled: Bool = true) -> some View {
        self
    }
}

// MARK: - @FocusState bridge
//
// `@FocusState` + `.focused(_:)` are iOS 15. On iOS 14 programmatic focus has to
// go through UIKit. Call sites are rewritten as:
//     @FocusState private var x: Bool        ->  @State private var x: Bool
//     .focused($x)                           ->  .compat14Focused($x)
// The bridge looks for the nearest text input in the responder hierarchy and
// makes it first responder. It is a heuristic (UIKit gives no other option on
// 14), but the probe sits next to the field it drives, so BFS from the probe's
// superview finds the right control in practice.

extension View {
    func compat14Focused(_ isFocused: Binding<Bool>) -> some View {
        self.background(
            Compat14FocusProbe(isFocused: isFocused)
                .frame(width: 0, height: 0)
                .allowsHitTesting(false)
        )
    }
}

struct Compat14FocusProbe: UIViewRepresentable {
    @Binding var isFocused: Bool

    func makeUIView(context: Context) -> UIView {
        let v = Compat14ProbeView()
        v.isUserInteractionEnabled = false
        v.onAttached = { [weak v] in
            guard let v = v else { return }
            Compat14FocusProbe.apply(isFocused: isFocused, near: v)
        }
        return v
    }

    func updateUIView(_ uiView: UIView, context: Context) {
        Compat14FocusProbe.apply(isFocused: isFocused, near: uiView)
    }

    @MainActor
    static func apply(isFocused: Bool, near probe: UIView) {
        DispatchQueue.main.async {
            if isFocused {
                if let field = findTextInput(near: probe), !field.isFirstResponder {
                    field.becomeFirstResponder()
                }
            } else if let responder = currentFirstResponder(), !(responder is Compat14ProbeView) {
                responder.resignFirstResponder()
            }
        }
    }

    /// Breadth-first search of the sibling/subtree space around the probe.
    @MainActor
    static func findTextInput(near probe: UIView) -> UIView? {
        var level: [UIView] = [probe]
        var seen = Set<ObjectIdentifier>()
        var depth = 0
        while depth < 6 && !level.isEmpty {
            var next: [UIView] = []
            for v in level {
                guard seen.insert(ObjectIdentifier(v)).inserted else { continue }
                if (v is UITextField || v is UITextView), v.window != nil, v.isUserInteractionEnabled {
                    return v
                }
                next.append(contentsOf: v.subviews)
                if let sv = v.superview { next.append(sv) }
            }
            level = next
            depth += 1
        }
        return nil
    }

    @MainActor
    static func currentFirstResponder() -> UIResponder? {
        for scene in UIApplication.shared.connectedScenes {
            guard let ws = scene as? UIWindowScene else { continue }
            for window in ws.windows {
                if let r = findResponder(in: window) { return r }
            }
        }
        return nil
    }

    @MainActor
    private static func findResponder(in view: UIView) -> UIResponder? {
        if view.isFirstResponder { return view }
        for sub in view.subviews {
            if let r = findResponder(in: sub) { return r }
        }
        return nil
    }
}

final class Compat14ProbeView: UIView {
    var onAttached: (() -> Void)?
    override func didMoveToWindow() {
        super.didMoveToWindow()
        if window != nil { onAttached?() }
    }
}

/// Bridges `@FocusState`'s `equals:` form (iOS 15) onto the Bool-based probe.
///
/// iOS 14 call sites look like:
///     @State private var focusedField: Field?
///     .compat14Focused(Compat14FocusBinding.isFocused($focusedField, equals: .key))
/// The getter answers "is this the focused field", the setter moves focus to it
/// (or clears it when the field resigns) — exactly the iOS 15 semantics.
enum Compat14FocusBinding {
    static func isFocused<T: Equatable>(_ selection: Binding<T?>, equals value: T) -> Binding<Bool> {
        Binding(
            get: { selection.wrappedValue == value },
            set: { focused in
                if focused {
                    selection.wrappedValue = value
                } else if selection.wrappedValue == value {
                    selection.wrappedValue = nil
                }
            }
        )
    }
}
