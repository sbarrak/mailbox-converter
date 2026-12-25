import SwiftUI
import AppKit
import UniformTypeIdentifiers

enum MailFormat: String, CaseIterable, Identifiable {
    case pst, zip, mbox, msg, olm, ost, maildir

    var id: Self { self }
    var name: String { self == .zip ? "EML" : self == .maildir ? "Maildir" : rawValue.uppercased() }
    var sourceLabel: String {
        switch self {
        case .zip: "EML (.zip only)"
        case .maildir: "Maildir (folder)"
        default: "\(name) (.\(rawValue))"
        }
    }
    var targetLabel: String {
        switch self {
        case .zip: "EML (folder)"
        case .olm, .ost: "\(name) (import only)"
        case .mbox: "MBOX (folder)"
        case .msg: "MSG (folder)"
        case .maildir: "Maildir (folder)"
        case .pst: "PST (one file)"
        }
    }
    var writable: Bool { self != .olm && self != .ost }
    var contentType: UTType { self == .zip ? .zip : UTType(filenameExtension: rawValue) ?? .data }
    static func identify(_ url: URL, folderFormat: MailFormat = .maildir) -> MailFormat? {
        if let byExtension = MailFormat(rawValue: url.pathExtension.lowercased()), byExtension != .maildir {
            return byExtension
        }
        if (try? url.resourceValues(forKeys: [.isDirectoryKey]).isDirectory) == true {
            return folderFormat
        }
        return nil
    }

    var hint: String {
        switch self {
        case .zip: "Drop one ZIP containing .eml messages"
        case .maildir: "Drop a Maildir folder"
        default: "Drop one .\(rawValue) archive"
        }
    }
}

final class Converter: ObservableObject {
    @Published private(set) var from: MailFormat = .pst
    @Published var to: MailFormat = .zip
    @Published var busy = false
    @Published var hovering = false
    @Published var message = "Choose or drop an archive to begin."
    @Published var isError = false
    @Published var output: URL?
    @Published private(set) var pending: Export?

    func setSource(_ format: MailFormat) {
        guard !busy, pending == nil, from != format else { return }
        from = format
        if to == format || !to.writable { to = format == .pst ? .zip : .pst }
    }

    func choose() {
        let panel = NSOpenPanel()
        panel.canChooseFiles = from != .maildir
        panel.canChooseDirectories = from == .maildir || from == .mbox
        panel.treatsFilePackagesAsDirectories = from == .mbox
        if from != .maildir { panel.allowedContentTypes = [from.contentType] }
        panel.allowsMultipleSelection = false
        if panel.runModal() == .OK, let url = panel.url { convert(url) }
    }

    private func chooseDestination() -> URL? {
        let panel = NSOpenPanel()
        panel.message = "Choose where to save the converted mail."
        panel.prompt = "Use This Folder"
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.canCreateDirectories = true
        panel.directoryURL = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Downloads/export eml", isDirectory: true)
        return panel.runModal() == .OK ? panel.url : nil
    }

    func convert(_ source: URL) {
        guard !busy, pending == nil else { return }
        guard let actual = MailFormat.identify(source, folderFormat: from == .mbox ? .mbox : .maildir) else {
            fail("Choose a mail archive in one of the listed formats.")
            return
        }
        setSource(actual)
        let target = to
        guard target != actual, target.writable, let root = chooseDestination() else { return }
        let destinationAccess = root.startAccessingSecurityScopedResource()
        busy = true
        isError = false
        output = nil
        message = "Reading \(source.lastPathComponent)…"
        DispatchQueue.global(qos: .userInitiated).async {
            defer { if destinationAccess { root.stopAccessingSecurityScopedResource() } }
            do {
                let export = try ArchiveExport.prepare(source: source, from: actual, to: target) {
                    DispatchQueue.main.async { self.message = "Converting to \(target.name)…" }
                }
                self.save(export, to: root)
            } catch {
                DispatchQueue.main.async { self.fail(error.localizedDescription) }
            }
        }
    }

    func retrySave() {
        guard !busy, let archive = pending, let root = chooseDestination() else { return }
        let access = root.startAccessingSecurityScopedResource()
        busy = true
        DispatchQueue.global(qos: .userInitiated).async {
            defer { if access { root.stopAccessingSecurityScopedResource() } }
            self.save(archive, to: root)
        }
    }

    private func fail(_ detail: String) {
        busy = false
        isError = true
        message = detail
    }

    private func save(_ archive: Export, to root: URL) {
        DispatchQueue.main.async { self.message = "Saving the converted mail…" }
        do {
            let item = try archive.save(to: root)
            DispatchQueue.main.async {
                self.busy = false
                self.pending = nil
                self.output = item
                self.isError = archive.problem != nil
                self.message = "Saved \(archive.count.formatted()) messages to \(item.lastPathComponent)."
                if archive.undated > 0 {
                    self.message += " \(archive.undated.formatted()) messages without a usable date were dated January 1, 1970."
                }
                if let problem = archive.problem {
                    self.message += " " + problem
                } else if archive.skippedItems > 0 {
                    self.message += " \(archive.skippedItems.formatted()) items were skipped."
                }
            }
        } catch {
            DispatchQueue.main.async {
                self.pending = archive
                self.fail(error.localizedDescription + " Choose another folder to save the converted mail.")
            }
        }
    }

    func drop(_ providers: [NSItemProvider]) -> Bool {
        guard !busy, pending == nil, !providers.isEmpty else { return false }
        guard providers.count == 1, let provider = providers.first else {
            fail("Drop one archive at a time.")
            return true
        }
        _ = provider.loadObject(ofClass: URL.self) { url, _ in
            DispatchQueue.main.async {
                if let url { self.convert(url) }
                else { self.fail("Could not open the dropped archive.") }
            }
        }
        return true
    }
}

struct ConversionView: View {
    @StateObject private var model = Converter()

    private var sourceSelection: Binding<MailFormat> {
        Binding(get: { model.from }, set: { model.setSource($0) })
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 22) {
            VStack(alignment: .leading, spacing: 6) {
                Text("Convert a mail archive").font(.system(size: 27, weight: .bold))
                Text("Choose the source and destination formats. Files stay on this Mac.")
                    .foregroundStyle(.secondary)
            }
            HStack(spacing: 24) {
                Picker("Convert from", selection: sourceSelection) {
                    ForEach(MailFormat.allCases) { format in
                        Text(format.sourceLabel).tag(format)
                    }
                }
                HStack(spacing: 8) {
                    Text("Convert to")
                    Menu {
                        ForEach(MailFormat.allCases) { format in
                            Button {
                                model.to = format
                            } label: {
                                if model.to == format {
                                    Label(format.targetLabel, systemImage: "checkmark")
                                } else {
                                    Text(format.targetLabel)
                                }
                            }
                            .disabled(format == model.from || !format.writable)
                        }
                    } label: {
                        Text(model.to.targetLabel)
                    }
                    .accessibilityLabel("Convert to")
                    .accessibilityValue(model.to.targetLabel)
                }
            }
            .pickerStyle(.menu)
            .disabled(model.busy || model.pending != nil)
            VStack(spacing: 12) {
                Image(systemName: model.busy ? "gearshape.2" : "tray.and.arrow.down")
                    .font(.system(size: 36)).foregroundStyle(Color.accentColor)
                Text(model.busy ? "Working on your archive…" : model.from.hint).font(.headline)
                if model.busy {
                    ProgressView().controlSize(.small)
                } else if model.pending != nil {
                    Button("Choose Another Folder…") { model.retrySave() }.controlSize(.large)
                } else {
                    Button(model.from == .maildir ? "Choose Folder…" : "Choose File…") {
                        model.choose()
                    }.controlSize(.large)
                }
            }
            .frame(maxWidth: .infinity, minHeight: 215)
            .background(model.hovering ? Color.accentColor.opacity(0.13) : Color.accentColor.opacity(0.06))
            .overlay(RoundedRectangle(cornerRadius: 14).strokeBorder(Color.accentColor.opacity(0.42),
                      style: StrokeStyle(lineWidth: 1.4, dash: [6])))
            .clipShape(RoundedRectangle(cornerRadius: 14))
            .onDrop(of: [.fileURL], isTargeted: $model.hovering, perform: model.drop)

            Label(model.message, systemImage: model.isError ? "exclamationmark.circle" : "info.circle")
                .foregroundColor(model.isError ? .red : .secondary)
                .textSelection(.enabled)
            if let item = model.output {
                Button("Show in Finder") { NSWorkspace.shared.activateFileViewerSelecting([item]) }
            }
            Spacer(minLength: 0)
        }
        .padding(28)
        .frame(maxWidth: 840)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
    }
}

@main struct MailboxConverter: App {
    @NSApplicationDelegateAdaptor(DockIcon.self) private var delegate

    var body: some Scene {
        WindowGroup("Mailbox Converter") {
            TabView {
                ConversionView()
                    .tabItem { Label("Conversion", systemImage: "arrow.left.arrow.right") }
                MailboxView()
                    .tabItem { Label("Mailbox Preview", systemImage: "envelope.open") }
            }
            .padding(12)
            .frame(minWidth: 790, minHeight: 535)
        }
        .defaultSize(width: 1060, height: 660)
        .windowResizability(.contentMinSize)
    }
}
