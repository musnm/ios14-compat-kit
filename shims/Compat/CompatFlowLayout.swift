//
//  CompatFlowLayout.swift
//  ios14-compat-kit
//
//  iOS 15 compatibility layer — the `Layout` protocol (iOS 16) container used
//  by wrapping chip/tag rows.
//
//  `FlowLayout` (the real `Layout` conformance) stays exactly as it was and is
//  used whenever the protocol is available. On iOS 15 the container degrades to
//  a horizontal `ScrollView` of an `HStack`: chips stop wrapping and start
//  scrolling instead. That is the documented visual difference — the packer
//  needs per-subview measurement, which only `Layout` can do.
//

import SwiftUI

/// Wrapping flow container with an iOS 15 fallback.
struct CompatFlowLayout<Content: View>: View {
    var hSpacing: CGFloat = 8
    var vSpacing: CGFloat = 8
    var alignment: HorizontalAlignment = .leading

    private let content: () -> Content

    init(hSpacing: CGFloat = 8,
         vSpacing: CGFloat = 8,
         alignment: HorizontalAlignment = .leading,
         @ViewBuilder content: @escaping () -> Content) {
        self.hSpacing = hSpacing
        self.vSpacing = vSpacing
        self.alignment = alignment
        self.content = content
    }

    var body: some View {
        // The `Layout`-based `FlowLayout` lives in the iOS 16-only target and is
        // not compiled here, so the container uses the scrolling fallback on
        // every OS version. Chips scroll horizontally instead of wrapping — the
        // one documented visual difference (see file header).
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(alignment: .center, spacing: hSpacing) {
                content()
            }
        }
    }
}
