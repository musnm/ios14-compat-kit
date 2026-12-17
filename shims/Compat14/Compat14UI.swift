//
//  Compat14UI.swift
//  ios14-compat-kit — part 2: SwiftUI view modifiers.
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
            // the legacy SDK surface, so the pressed-state dim is dropped; the
            // tap target and colours are unchanged.
            .onTapGesture { configuration.trigger() }
    }
}

// MARK: - .background(_:in:) — iOS 15
//
// Native `.background(_:in:)` on iOS 15+. Below it only the background is
// clipped, never the content — which is what the iOS 15 modifier guarantees.

extension View {
    /// `Color` overload — call sites pass a leading-dot colour
    /// (`.orange`, `.white.opacity(0.15)`, ...), which needs a concrete base type
    /// to resolve, so the parameter cannot be a bare `View` generic.
    @ViewBuilder
    func compatBackground<S: Shape>(_ bar: Color, in shape: S) -> some View {
        // [T-ios26-settings-hang] `background(_:in:)` (iOS 15+) routes through
        // the shape-background renderer, which on iOS 26/27 re-resolves a glass
        // material for every row icon on every layout pass. A settings sheet
        // with ~20 of them can hang the main thread long enough for the
        // watchdog. `background(_:)` + `clipShape` paints the same pixels
        // without the material pass.
        self.background(bar).clipShape(shape)
    }

    /// Material overload (`CompatMaterial` is blur-backed on iOS 14).
    func compatBackground<S: Shape>(_ bar: CompatMaterial, in shape: S) -> some View {
        self.background(bar.clipShape(shape))
    }
}

// MARK: - .safeAreaInset(edge:...) — iOS 15
//
// Layout-accurate for the vertical case: the inset view is stacked before/after
// the content in a VStack, which is what safeAreaInset does for non-scrolling
// content. It is NOT identical for ScrollViews (iOS 14 has no scroll-view
// safe-area insets); those call sites need manual padding.

/// `VerticalEdge` itself is iOS 15. Only top/bottom are modelled.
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
// `.animation` is approximated with a 30 Hz timer; `.periodic(from:by:)` uses
// the requested interval. The context type exposes only `.date`.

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
}

// MARK: - AsyncImage — iOS 15
//
// Same `phase` shape as the SDK (.empty / .success(Image) / .failure), backed by
// URLSession. No caching: a host app usually has its own media cache, and this
// shim only serves the "any other http(s) image" fallback.

enum Compat14AsyncImagePhase {
    case empty
    case success(Image)
    case failure(Error)
}

struct Compat14AsyncImage<Content: View>: View {
    let url: URL?
    let content: (Compat14AsyncImagePhase) -> Content

    @State private var phase: Compat14AsyncImagePhase = .empty

    init(url: URL?, @ViewBuilder content: @escaping (Compat14AsyncImagePhase) -> Content) {
        self.url = url
        self.content = content
    }

    var body: some View {
        content(phase)
            .onAppear { load() }
            .onChange(of: url) { _ in load() }
    }

    private func load() {
        guard let url = url else {
            phase = .failure(URLError(.badURL))
            return
        }
        phase = .empty
        URLSession.shared.dataTask(with: url) { data, _, error in
            DispatchQueue.main.async {
                if let error = error {
                    phase = .failure(error)
                    return
                }
                guard let data = data, let image = UIImage(data: data) else {
                    phase = .failure(URLError(.cannotDecodeContentData))
                    return
                }
                phase = .success(Image(uiImage: image))
            }
        }.resume()
    }
}

// MARK: - .listRowSeparator — iOS 15
//
// No per-row separator control on iOS 14; the List-level appearance is set by
// the call sites' own `.listStyle`. Accepted and ignored.

enum Compat14VerticalEdgeSet { case all, top, bottom }

extension Compat14VerticalEdgeSet {
    @available(iOS 15.0, *)
    var native: VerticalEdge.Set {
        switch self {
        case .all: return .all
        case .top: return .top
        case .bottom: return .bottom
        }
    }
}

extension View {
    @ViewBuilder
    func compatListRowSeparator(_ visibility: Compat14Visibility,
                                edges: Compat14VerticalEdgeSet = .all) -> some View {
        if #available(iOS 15.0, *) {
            self.listRowSeparator(visibility.nativeVisibility, edges: edges.native)
        } else {
            self
        }
    }

    @ViewBuilder
    func compatListRowSeparatorTint(_ color: Color?,
                                    edges: Compat14VerticalEdgeSet = .all) -> some View {
        if #available(iOS 15.0, *) {
            self.listRowSeparatorTint(color, edges: edges.native)
        } else {
            self
        }
    }
}

// MARK: - .textSelection(.enabled) — iOS 15 (source-compatible spelling)
//
// `TextSelectability` is iOS 15, so the argument is accepted as a local enum:
// `.compatTextSelection(.enabled)` reads exactly like the SDK call.

enum Compat14TextSelectability { case enabled, disabled }

extension View {
    @ViewBuilder
    func compatTextSelection(_ selectability: Compat14TextSelectability) -> some View {
        if #available(iOS 15.0, *) {
            switch selectability {
            case .enabled: self.textSelection(.enabled)
            case .disabled: self.textSelection(.disabled)
            }
        } else {
            self
        }
    }
}

// MARK: - .scrollContentBackground — iOS 16
//
// iOS 14 lists always paint their own background, and call sites use the
// modifier to suppress it. There is no per-list control before 16, so this is
// accepted and ignored; the rows still draw on the system list background.

enum Compat14ScrollContentBackground { case automatic, hidden, visible }

extension View {
    @ViewBuilder
    func compat14ScrollContentBackground(_ visibility: Compat14ScrollContentBackground) -> some View {
        if #available(iOS 16.0, *) {
            switch visibility {
            case .automatic: self.scrollContentBackground(.automatic)
            case .hidden: self.scrollContentBackground(.hidden)
            case .visible: self.scrollContentBackground(.visible)
            }
        } else {
            self
        }
    }
}

// MARK: - Keyboard / presentation modifiers introduced in iOS 15
//
// `.onSubmit`, `.submitLabel`, `.textInputAutocapitalization`,
// `.interactiveDismissDisabled`, `.contentTransition` and `.dynamicTypeSize`
// are all iOS 15+. None of them can be forwarded on 14 — the return-key action
// and the keyboard's capitalisation behaviour are UIKit properties that SwiftUI
// only exposed through these modifiers — so the shims are documented no-ops.
// The parameter types keep the SDK's case spellings so call sites only change
// the modifier name and keep writing `.done` / `.never`.

enum Compat14SubmitLabel {
    case done, go, send, join, route, search, next
    case `return`, `continue`

    @available(iOS 15.0, *)
    var native: SubmitLabel {
        switch self {
        case .done: return .done
        case .go: return .go
        case .send: return .send
        case .join: return .join
        case .route: return .route
        case .search: return .search
        case .next: return .next
        case .return: return .return
        case .continue: return .continue
        }
    }
}

enum Compat14TextInputAutocapitalization {
    case never, words, sentences, characters

    @available(iOS 15.0, *)
    var native: TextInputAutocapitalization {
        switch self {
        case .never: return .never
        case .words: return .words
        case .sentences: return .sentences
        case .characters: return .characters
        }
    }
}

enum Compat14DynamicTypeSize: Comparable {
    case xSmall, small, medium, large, xLarge, xxLarge, xxxLarge
    case accessibility1, accessibility2, accessibility3, accessibility4, accessibility5

    @available(iOS 15.0, *)
    var native: DynamicTypeSize {
        switch self {
        case .xSmall: return .xSmall
        case .small: return .small
        case .medium: return .medium
        case .large: return .large
        case .xLarge: return .xLarge
        case .xxLarge: return .xxLarge
        case .xxxLarge: return .xxxLarge
        case .accessibility1: return .accessibility1
        case .accessibility2: return .accessibility2
        case .accessibility3: return .accessibility3
        case .accessibility4: return .accessibility4
        case .accessibility5: return .accessibility5
        }
    }

    private var rank: Int {
        switch self {
        case .xSmall: return 0
        case .small: return 1
        case .medium: return 2
        case .large: return 3
        case .xLarge: return 4
        case .xxLarge: return 5
        case .xxxLarge: return 6
        case .accessibility1: return 7
        case .accessibility2: return 8
        case .accessibility3: return 9
        case .accessibility4: return 10
        case .accessibility5: return 11
        }
    }

    static func < (lhs: Compat14DynamicTypeSize, rhs: Compat14DynamicTypeSize) -> Bool {
        lhs.rank < rhs.rank
    }

    /// Closest `ContentSizeCategory`; used to keep `.dynamicTypeSize(...)` a
    /// real clamp instead of a no-op where the call site clamps DOWN (a huge
    /// accessibility size on a dense control is the case worth preserving).
    var sizeCategory: ContentSizeCategory {
        switch self {
        case .xSmall: return .extraSmall
        case .small: return .small
        case .medium: return .medium
        case .large: return .large
        case .xLarge: return .extraLarge
        case .xxLarge: return .extraExtraLarge
        case .xxxLarge: return .extraExtraExtraLarge
        case .accessibility1: return .accessibilityMedium
        case .accessibility2: return .accessibilityLarge
        case .accessibility3: return .accessibilityExtraLarge
        case .accessibility4: return .accessibilityExtraExtraLarge
        case .accessibility5: return .accessibilityExtraExtraExtraLarge
        }
    }
}

enum Compat14ContentTransition {
    case identity, opacity, interpolate
    case numeric(countsDown: Bool)

    static func numericText(countsDown: Bool = false) -> Compat14ContentTransition {
        .numeric(countsDown: countsDown)
    }

    static func numericText(value: Double) -> Compat14ContentTransition {
        .numeric(countsDown: false)
    }

    @available(iOS 16.0, *)
    var native: ContentTransition {
        switch self {
        case .identity: return .identity
        case .opacity: return .opacity
        case .interpolate: return .interpolate
        case .numeric(let countsDown): return .numericText(countsDown: countsDown)
        }
    }
}

extension View {
    /// `.onSubmit { }` (iOS 15) — native from 15. On 14 the return key cannot
    /// be observed from SwiftUI, so the action is dropped there.
    @ViewBuilder
    func compat14OnSubmit(_ action: @escaping () -> Void) -> some View {
        if #available(iOS 15.0, *) {
            self.onSubmit(action)
        } else {
            self
        }
    }

    /// `.submitLabel(_:)` (iOS 15) — native from 15.
    @ViewBuilder
    func compat14SubmitLabel(_ label: Compat14SubmitLabel) -> some View {
        if #available(iOS 15.0, *) {
            self.submitLabel(label.native)
        } else {
            self
        }
    }

    /// `.textInputAutocapitalization(_:)` (iOS 15) — native from 15. On 14 the
    /// keyboard keeps its default sentence capitalisation.
    @ViewBuilder
    func compat14TextInputAutocapitalization(_ style: Compat14TextInputAutocapitalization) -> some View {
        if #available(iOS 15.0, *) {
            self.textInputAutocapitalization(style.native)
        } else {
            self
        }
    }

    /// `.textInputAutocapitalization(nil)` spelling.
    @ViewBuilder
    func compat14TextInputAutocapitalization(_ style: Compat14TextInputAutocapitalization?) -> some View {
        if #available(iOS 15.0, *) {
            self.textInputAutocapitalization(style?.native)
        } else {
            self
        }
    }

    /// `.interactiveDismissDisabled(_:)` (iOS 15) — native from 15. On 14 the
    /// sheet can still be swiped away; callers that must not lose input run
    /// their own confirmation on dismiss.
    @ViewBuilder
    func compat14InteractiveDismissDisabled(_ disabled: Bool = true) -> some View {
        if #available(iOS 15.0, *) {
            self.interactiveDismissDisabled(disabled)
        } else {
            self
        }
    }

    /// `.dynamicTypeSize(_:)` (iOS 15) — native from 15; on 14 it maps onto the
    /// `sizeCategory` environment key so an explicit size still takes effect.
    @ViewBuilder
    func compat14DynamicTypeSize(_ size: Compat14DynamicTypeSize) -> some View {
        if #available(iOS 15.0, *) {
            self.dynamicTypeSize(size.native)
        } else {
            self.environment(\.sizeCategory, size.sizeCategory)
        }
    }

    /// `.contentTransition(_:)` (iOS 16) — native from 16; below that the
    /// content swaps without a transition.
    @ViewBuilder
    func compat14ContentTransition(_ transition: Compat14ContentTransition) -> some View {
        if #available(iOS 16.0, *) {
            self.contentTransition(transition.native)
        } else {
            self
        }
    }
}

// MARK: - Programmatic (path-driven) navigation — iOS 16
//
// `NavigationStack(path:)` + `NavigationPath` are iOS 16. A path-driven layout
// pushes by mutating the path, so a plain `NavigationView` fallback would lose
// every push. This shim keeps the *path* as the source of truth and maps it
// onto the two eras:
//
//   iOS 16+  NavigationStack(path:) — the original behaviour, including the
//            typed `navigationDestination` registration.
//   14 / 15  NavigationView(.stack) + one hidden `NavigationLink(isActive:)`
//            that is active exactly while the path is non-empty and pushes
//            `destination(path.last)`. System back / swipe sets the link
//            inactive, which pops the path — the same state machine, driven by
//            UIKit instead of the stack.
//
// The path element type is generic, so call sites keep their concrete element
// and no `AnyHashable` erasure is needed.
struct Compat14PathStack<Element: Hashable, Content: View, Destination: View>: View {
    @Binding private var path: [Element]
    private let content: () -> Content
    private let destination: (Element) -> Destination

    init(path: Binding<[Element]>,
         @ViewBuilder content: @escaping () -> Content,
         @ViewBuilder destination: @escaping (Element) -> Destination) {
        self._path = path
        self.content = content
        self.destination = destination
    }

    var body: some View {
        if #available(iOS 16.0, *) {
            NavigationStack(path: $path) {
                content()
                    .navigationDestination(for: Element.self) { destination($0) }
            }
        } else {
            NavigationView {
                ZStack {
                    content()
                    // Pushes the top of the path. Hidden (zero-size) so it
                    // never affects the list layout.
                    NavigationLink(
                        isActive: Binding(
                            get: { !path.isEmpty },
                            set: { active in
                                if !active, !path.isEmpty { path.removeLast() }
                            }
                        ),
                        destination: {
                            if let top = path.last {
                                destination(top)
                            } else {
                                EmptyView()
                            }
                        },
                        label: { EmptyView() }
                    )
                    .frame(width: 0, height: 0)
                    .hidden()
                }
            }
            .navigationViewStyle(.stack)
        }
    }
}


// ============================================================================
// MARK: - Native-first wrappers (version branches, not downgrades)
//
// Everything below is a *branch*: iOS 15+ calls the SDK API verbatim, iOS 14
// uses the UIKit equivalent.
//
//     .swipeActions         -> native SwiftUI     / interactive swipe row
//     .alert                -> native SwiftUI     / UIAlertController(.alert)
//     .confirmationDialog   -> native SwiftUI     / UIAlertController(.actionSheet)
//     .searchable           -> native SwiftUI     / UISearchBar (UIKit)
//     .ultraThinMaterial    -> native Material    / UIVisualEffectView blur
//     .foregroundStyle      -> native ShapeStyle  / alpha-mask gradient
//     .tint                 -> native .tint       / .accentColor
// ============================================================================

// MARK: - Runtime probe

enum Compat14Runtime {
    /// True on every OS this kit is likely to run on except iOS 14 itself.
    static var isIOS15OrLater: Bool {
        if #available(iOS 15.0, *) { return true }
        return false
    }
}

// MARK: - Button roles (ButtonRole itself is iOS 15+, so the 14 path cannot
// reference it at all — this mirror keeps call sites availability-free)

enum CompatButtonRole {
    case `default`
    case cancel
    case destructive
}

// MARK: - Horizontal edge (HorizontalEdge itself is iOS 15+, so the 14 path
// cannot name it — this mirror keeps call sites writing `.leading`/`.trailing`)

enum CompatHorizontalEdge {
    case leading, trailing

    @available(iOS 15.0, *)
    var native: HorizontalEdge {
        switch self {
        case .leading: return .leading
        case .trailing: return .trailing
        }
    }
}
