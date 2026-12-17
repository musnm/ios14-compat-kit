//
//  CompatShareLink.swift
//  ios14-compat-kit
//
//  iOS 15 compatibility layer — `ShareLink` (iOS 16).
//
//  The common shape is a toolbar button that shares a file URL. On iOS 16+ this
//  forwards to the real `ShareLink` (so the system renders its own share glyph
//  and popover on iPad); on iOS 15 it presents a `UIActivityViewController`
//  through a `.sheet`, which is what ShareLink does underneath anyway.
//

import SwiftUI
import UIKit

/// Minimal `ShareLink(item: URL)` replacement.
struct CompatShareLink: View {
    let url: URL
    var subject: String?
    var label: AnyView?

    @State private var isSharing = false

    /// `ShareLink(item:)` with the default label (the system share glyph).
    init(item url: URL, subject: String? = nil) {
        self.url = url
        self.subject = subject
        self.label = nil
    }

    /// `ShareLink(item:label:)`.
    init<Label: View>(item url: URL,
                      subject: String? = nil,
                      @ViewBuilder label: () -> Label) {
        self.url = url
        self.subject = subject
        self.label = AnyView(label())
    }

    @ViewBuilder
    var body: some View {
        if #available(iOS 16.0, *) {
            if let label {
                ShareLink(item: url) { label }
            } else {
                ShareLink(item: url)
            }
        } else {
            Button {
                isSharing = true
            } label: {
                if let label {
                    label
                } else {
                    Image(systemName: "square.and.arrow.up")
                }
            }
            .sheet(isPresented: $isSharing) {
                CompatActivityView(items: [url])
            }
        }
    }
}

/// `UIActivityViewController` bridge used by the iOS 15 share fallback.
struct CompatActivityView: UIViewControllerRepresentable {
    let items: [Any]

    func makeUIViewController(context: Context) -> UIActivityViewController {
        UIActivityViewController(activityItems: items, applicationActivities: nil)
    }

    func updateUIViewController(_ controller: UIActivityViewController, context: Context) {}
}
