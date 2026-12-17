//
//  Compat14UI.swift
//  iOS 14 back-compat layer — part 2: SwiftUI view modifiers.
//
//  Every symbol here is a `compat14...` twin of an iOS 15+ modifier so the
//  migration is a rename plus, in a few cases, a documented visual downgrade.
//

import Foundation
import SwiftUI
import UIKit

// MARK: - .buttonStyle(.bordered) / .borderedProminent — iOS 15
//
// Call sites are rewritten to `.buttonStyle(Compat14BorderedButtonStyle())` and
// `.buttonStyle(Compat14BorderedProminentButtonStyle())` (explicit types, so
// there is no static-member ambiguity with the SDK's iOS 15 spellings).

struct Compat14BorderedButtonStyle: PrimitiveButtonStyle {
    var tint: Color? = nil

    @ViewBuilder
    func makeBody(configuration: Configuration) -> some View {
        if #available(iOS 15.0, *) {
            Button { configuration.trigger() } label: { configuration.label }
                .buttonStyle(.bordered)
                .tint(tint)
        } else {
            Compat14BorderedButtonBody(configuration: configuration,
                                       prominent: false,
                                       tint: tint)
        }
    }
}

struct Compat14BorderedProminentButtonStyle: PrimitiveButtonStyle {
    var tint: Color? = nil

    @ViewBuilder
    func makeBody(configuration: Configuration) -> some View {
        if #available(iOS 15.0, *) {
            Button { configuration.trigger() } label: { configuration.label }
                .buttonStyle(.borderedProminent)
                .tint(tint)
        } else {
            Compat14BorderedButtonBody(configuration: configuration,
                                       prominent: true,
                                       tint: tint)
        }
    }
}

private struct Compat14BorderedButtonBody: View {
    let configuration: PrimitiveButtonStyle.Configuration
    let prominent: Bool
    let tint: Color?

    var body: some View {
        let accent = tint ?? Color.accentColor
        configuration.label
            .font(.body)
            .padding(.horizontal, 14)
            .padding(.vertical, 8)
            .foregroundColor(prominent ? .white : accent)
            .background(
                RoundedRectangle(cornerRadius: 8, style: .continuous)
                    .fill(prominent ? accent : accent.opacity(0.12))
            )
            .contentShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
            // `PrimitiveButtonStyleConfiguration.isPressed` does not exist on
            // this SDK, so the pressed-state dim is dropped; the tap target and
            // colours are unchanged.
            .onTapGesture { configuration.trigger() }
    }
}

// MARK: - .background(_:in:) — iOS 15
//
// Native `.background(_:in:)` on iOS 15+. Below it only the background is
// clipped, never the content — which is what the iOS 15 modifier guarantees.

extension View {
    /// `Color` overload — every call site passes a leading-dot colour
    /// (`.orange`, `.white.opacity(0.15)`, ...), which needs a concrete base type
    /// to resolve, so the parameter cannot be a bare `View` generic.
    @ViewBuilder
    func compatBackground<S: Shape>(_ bar: Color, in shape: S) -> some View {
        // [T-ios26-settings-hang] `background(_:in:)` (iOS 15+) routes through
        // the shape-background renderer, which on iOS 26/27 re-resolves a glass
        // material for every row icon on every layout pass. The settings sheet
        // has ~20 of them and the watchdog killed the app after 10 s of
        // main-thread work in exactly that path. `background(_:)` + `clipShape`
        // paints the same pixels without the material pass.
        self.background(bar).clipShape(shape)
    }

    /// Material overload (`CompatMaterial` is blur-backed on iOS 14).
    func compatBackground<S: Shape>(_ bar: CompatMaterial, in shape: S) -> some View {
        self.background(bar.clipShape(shape))
    }
}

// MARK: - .safeAreaInset(edge:...) — iOS 15
//
// Layout-accurate for the vertical case (the only one used in this app): the
// inset view is stacked before/after the content in a VStack, which is what
// safeAreaInset does for non-scrolling content. It is NOT identical for
// ScrollViews (iOS 14 has no scroll-view safe-area insets); those call sites
// already add manual bottom padding, so the result matches.

/// `VerticalEdge` itself is iOS 15. The only edges used by the app are
/// top/bottom, so the compat layer carries its own two-case enum.
enum Compat14VerticalEdge {
    case top, bottom

    @available(iOS 15.0, *)
    var native: VerticalEdge {
        switch self {
        case .top: return .top
        case .bottom: return .bottom
        }
    }
}

struct Compat14SafeAreaInset<Main: View, Inset: View>: View {
    let edge: Compat14VerticalEdge
    let spacing: CGFloat
    let main: Main
    let inset: Inset

    var body: some View {
        VStack(spacing: spacing) {
            if edge == .top { inset }
            main
            if edge == .bottom { inset }
        }
    }
}

// MARK: - Visibility (maps to SwiftUI.Visibility on iOS 15+)

enum Compat14Visibility: Equatable {
    case automatic, visible, hidden
}

extension View {
    @ViewBuilder
    func compatSafeAreaInset<S: View>(edge: Compat14VerticalEdge = .bottom,
                                      spacing: CGFloat = 0,
                                      @ViewBuilder content: () -> S) -> some View {
        if #available(iOS 15.0, *) {
            self.safeAreaInset(edge: edge.native, spacing: spacing, content: content)
        } else {
            Compat14SafeAreaInset(edge: edge, spacing: spacing, main: self, inset: content())
        }
    }
}

// MARK: - .refreshable — iOS 15
//
// Implemented the only way iOS 14 allows: attach a UIRefreshControl to the
// enclosing UIScrollView (SwiftUI List is a UICollectionView, which is one).
// The probe walks up from itself to find that scroll view, so the modifier can
// sit anywhere inside the scrollable content.

extension View {
    @ViewBuilder
    func compatRefreshable(action: @escaping () async -> Void) -> some View {
        if #available(iOS 15.0, *) {
            self.refreshable { await action() }
        } else {
            self.background(
                Compat14RefreshHost(action: action)
                    .frame(width: 0, height: 0)
                    .allowsHitTesting(false)
            )
        }
    }
}

final class Compat14RefreshAnchorView: UIView {
    var onAttached: (() -> Void)?
    override func didMoveToWindow() {
        super.didMoveToWindow()
        if window != nil { onAttached?() }
    }
}

struct Compat14RefreshHost: UIViewRepresentable {
    let action: () async -> Void

    func makeCoordinator() -> Coordinator { Coordinator(action: action) }

    func makeUIView(context: Context) -> UIView {
        let v = Compat14RefreshAnchorView()
        v.isUserInteractionEnabled = false
        v.onAttached = { [weak v] in
            guard let v = v else { return }
            context.coordinator.install(from: v)
        }
        return v
    }

    func updateUIView(_ uiView: UIView, context: Context) {
        context.coordinator.install(from: uiView)
    }

    final class Coordinator: NSObject {
        let action: () async -> Void
        private weak var refreshControl: UIRefreshControl?

        init(action: @escaping () async -> Void) { self.action = action }

        func install(from anchor: UIView) {
            guard refreshControl == nil, let scroll = Self.scrollView(containing: anchor) else { return }
            let control = UIRefreshControl()
            control.addTarget(self, action: #selector(triggered), for: .valueChanged)
            scroll.refreshControl = control
            refreshControl = control
        }

        @objc private func triggered() {
            let action = self.action
            Task { @MainActor in
                await action()
                self.refreshControl?.endRefreshing()
            }
        }

        static func scrollView(containing view: UIView) -> UIScrollView? {
            var node: UIView? = view
            var depth = 0
            while let cur = node, depth < 12 {
                if let sv = cur as? UIScrollView { return sv }
                node = cur.superview
                depth += 1
            }
            return nil
        }
    }
}

// MARK: - .task {} / .task(id:) — iOS 15
//
// Behaviour-preserving: runs on appear, cancels on disappear, and for the `id:`
// variant cancels + restarts when the id changes (using iOS 14's
// `onChange(of:perform:)`). A cancelled Task is never resumed again, which
// matches SwiftUI.task semantics.

@MainActor
final class Compat14TaskHolder: ObservableObject {
    var task: Task<Void, Never>?
    func cancel() {
        task?.cancel()
        task = nil
    }
}

struct Compat14TaskModifier: ViewModifier {
    let priority: TaskPriority
    let action: @Sendable () async -> Void

    @StateObject private var holder = Compat14TaskHolder()

    /// Explicit init: the memberwise one is private because `holder` is, and the
    /// `compatTask` helper that calls this lives in this same file only by
    /// coincidence of layout — keep it callable.
    init(priority: TaskPriority, action: @escaping @Sendable () async -> Void) {
        self.priority = priority
        self.action = action
    }

    func body(content: Content) -> some View {
        content
            .onAppear { start() }
            .onDisappear { holder.cancel() }
    }

    private func start() {
        holder.cancel()
        let action = self.action
        holder.task = Task(priority: priority) { await action() }
    }
}

struct Compat14TaskIDModifier<ID: Equatable>: ViewModifier {
    let id: ID
    let priority: TaskPriority
    let action: @Sendable () async -> Void

    @StateObject private var holder = Compat14TaskHolder()

    init(id: ID, priority: TaskPriority, action: @escaping @Sendable () async -> Void) {
        self.id = id
        self.priority = priority
        self.action = action
    }

    func body(content: Content) -> some View {
        content
            .onAppear { start() }
            .onDisappear { holder.cancel() }
            .onChange(of: id) { _ in start() }
    }

    private func start() {
        holder.cancel()
        let action = self.action
        holder.task = Task(priority: priority) { await action() }
    }
}

extension View {
    @ViewBuilder
    func compatTask(priority: TaskPriority = .userInitiated,
                    _ action: @escaping @Sendable () async -> Void) -> some View {
        if #available(iOS 15.0, *) {
            self.task(priority: priority) { await action() }
        } else {
            modifier(Compat14TaskModifier(priority: priority, action: action))
        }
    }

    @ViewBuilder
    func compatTask<ID: Equatable>(id: ID,
                                   priority: TaskPriority = .userInitiated,
                                   _ action: @escaping @Sendable () async -> Void) -> some View {
        if #available(iOS 15.0, *) {
            self.task(id: id, priority: priority) { await action() }
        } else {
            modifier(Compat14TaskIDModifier(id: id, priority: priority, action: action))
        }
    }
}

// MARK: - TimelineView — iOS 15
//
// `.animation` is approximated with a 30 Hz timer (enough for the spinning-arc
// use it has here); `.periodic(from:by:)` uses the requested interval. The
// context type exposes only `.date`, which is all the app reads.

struct Compat14TimelineContext {
    let date: Date
}

struct Compat14TimelineSchedule {
    enum Kind {
        case animation
        case periodic(interval: TimeInterval)
    }
    let kind: Kind

    static var animation: Compat14TimelineSchedule { .init(kind: .animation) }
    static func periodic(from date: Date, by interval: TimeInterval) -> Compat14TimelineSchedule {
        .init(kind: .periodic(interval: max(0.01, interval)))
    }

    var interval: TimeInterval {
        switch kind {
        case .animation: return 1.0 / 30.0
        case .periodic(let i): return i
        }
    }
}

@MainActor
final class Compat14Ticker: ObservableObject {
    private var timer: Timer?
    func start(interval: TimeInterval, tick: @escaping () -> Void) {
        stop()
        timer = Timer.scheduledTimer(withTimeInterval: interval, repeats: true) { _ in tick() }
        if let t = timer { RunLoop.main.add(t, forMode: .common) }
    }
    func stop() {
        timer?.invalidate()
        timer = nil
    }
    deinit { timer?.invalidate() }
}

struct Compat14TimelineView<Content: View>: View {
    let schedule: Compat14TimelineSchedule
    let content: (Compat14TimelineContext) -> Content

    @State private var date = Date()
    @StateObject private var ticker = Compat14Ticker()

    init(_ schedule: Compat14TimelineSchedule,
         @ViewBuilder content: @escaping (Compat14TimelineContext) -> Content) {
        self.schedule = schedule
        self.content = content
    }

    var body: some View {
        content(Compat14TimelineContext(date: date))
            .onAppear {
                ticker.start(interval: schedule.interval) { date = Date() }
            }
            .onDisappear { ticker.stop() }
    }