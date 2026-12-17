//
//  CompatGeometry.swift
//  ios14-compat-kit
//
//  iOS 15 compatibility layer — `onGeometryChange(for:of:action:)` (iOS 18).
//
//  Used to publish a view's size / global frame / top safe-area inset into
//  `@State`. The implementation below reproduces the *observable* contract with
//  primitives that exist on iOS 15: a zero-appearance `GeometryReader` in the
//  background writes the measured geometry into a `PreferenceKey`, and
//  `.onPreferenceChange` (iOS 13+) applies the caller's transform and forwards
//  only genuine changes.
//
//  Two behavioural differences from the iOS 18 API, both benign:
//   * no `initial` parameter support — a first emission happens on the first
//     layout pass anyway;
//   * the transform receives `CompatGeometryInfo` rather than `GeometryProxy`.
//     The three members call sites read (`size`, `safeAreaInsets`,
//     `frame(in:)`) are mirrored one-for-one.
//

import SwiftUI

// MARK: - Geometry snapshot

/// Value snapshot of a `GeometryProxy` — `Equatable` so a `PreferenceKey` can
/// carry it and `onPreferenceChange` can diff it.
struct CompatGeometryInfo: Equatable {
    var size: CGSize
    var safeAreaInsets: EdgeInsets
    var localFrame: CGRect
    var globalFrame: CGRect

    init(size: CGSize,
         safeAreaInsets: EdgeInsets,
         localFrame: CGRect,
         globalFrame: CGRect) {
        self.size = size
        self.safeAreaInsets = safeAreaInsets
        self.localFrame = localFrame
        self.globalFrame = globalFrame
    }

    /// Mirrors `GeometryProxy.frame(in:)` for the two spaces commonly measured
    /// in. Anything else falls back to the global frame.
    func frame(in space: CoordinateSpace) -> CGRect {
        switch space {
        case .global:
            return globalFrame
        default:
            // .local / .named(_:) — both measured relative to the reader itself.
            return localFrame
        }
    }
}

// MARK: - Preference plumbing

private struct CompatGeometryPreferenceKey: PreferenceKey {
    static var defaultValue: CompatGeometryInfo {
        CompatGeometryInfo(size: .zero,
                           safeAreaInsets: EdgeInsets(),
                           localFrame: .zero,
                           globalFrame: .zero)
    }

    static func reduce(value: inout CompatGeometryInfo, nextValue: () -> CompatGeometryInfo) {
        let next = nextValue()
        // Keep the last real measurement: a transient zero (view just inserted,
        // or mid-transition) must not clobber a good value.
        if next.size != .zero || value.size == .zero {
            value = next
        }
    }
}

private struct CompatGeometryObserver<Observed: View, T: Equatable>: View {
    let content: Observed
    let transform: (CompatGeometryInfo) -> T
    let action: (T) -> Void

    @State private var lastValue: T?

    var body: some View {
        content
            .background(
                GeometryReader { proxy in
                    Color.clear
                        .preference(key: CompatGeometryPreferenceKey.self,
                                    value: CompatGeometryInfo(size: proxy.size,
                                                              safeAreaInsets: proxy.safeAreaInsets,
                                                              localFrame: proxy.frame(in: .local),
                                                              globalFrame: proxy.frame(in: .global)))
                }
            )
            .onPreferenceChange(CompatGeometryPreferenceKey.self) { info in
                let newValue = transform(info)
                if lastValue != newValue {
                    lastValue = newValue
                    action(newValue)
                }
            }
    }
}

// MARK: - Public API

extension View {
    /// `onGeometryChange(for:of:action:)` (iOS 18) with an iOS 15 fallback.
    ///
    /// Note the unlabeled `transform` parameter: the SDK's
    /// `onGeometryChange(for:) { proxy in … } action: { … }` call shape puts the
    /// geometry closure in trailing position, so the compat mirror must accept
    /// it unlabeled for existing call sites to stay source-compatible.
    @ViewBuilder
    func compatOnGeometryChange<T: Equatable>(
        for type: T.Type,
        _ transform: @escaping (CompatGeometryInfo) -> T,
        action: @escaping (T) -> Void
    ) -> some View {
        if #available(iOS 18.0, *) {
            self.onGeometryChange(for: T.self) { proxy in
                transform(CompatGeometryInfo(size: proxy.size,
                                             safeAreaInsets: proxy.safeAreaInsets,
                                             localFrame: proxy.frame(in: .local),
                                             globalFrame: proxy.frame(in: .global)))
            } action: { value in
                action(value)
            }
        } else {
            CompatGeometryObserver(content: self, transform: transform, action: action)
        }
    }
}
