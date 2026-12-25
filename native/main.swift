import SwiftUI
import AppKit
import UniformTypeIdentifiers

enum MailFormat: String, CaseIterable, Identifiable {
    case pst, zip, mbox, msg, olm, ost, maildir

    var id: Self { self }
    var name: String { self == .zip ? "EML" : self == .maildir ? "Maildir" : rawValue.uppercased() }
    var sourceLabel: String {
        switch self {
        case .zip: "EML (.eml or ZIP)"
        case .maildir: "Maildir (folder)"
        default: "\(name) (.\(rawValue))"
        }
    }
    var targetLabel: String {
        switch self {
        case .zip: "EML"
        case .olm, .ost: "\(name) (import only)"
        case .mbox: "MBOX"
        case .msg: "MSG"
        case .maildir: "Maildir"
        case .pst: "PST"
        }
    }
    var writable: Bool { self != .olm && self != .ost }
    var contentType: UTType { self == .zip ? .zip : UTType(filenameExtension: rawValue) ?? .data }
    static func detect(_ urls: [URL]) throws -> MailFormat {
        let access = urls.filter { $0.startAccessingSecurityScopedResource() }
        defer { access.forEach { $0.stopAccessingSecurityScopedResource() } }
        let stage = try ArchiveRuntime.staging("Detect")
        defer { try? FileManager.default.removeItem(at: stage) }
        let manifest = stage.appendingPathComponent("inputs.json")
        try JSONEncoder().encode(urls.map { $0.path }).write(to: manifest)
        guard let script = Bundle.main.url(forResource: "detect", withExtension: "py",
            subdirectory: "Mailbox Converter Backend") else {
            throw ExportError("The mailbox detector is missing.")
        }
        let data = try ArchiveRuntime.run(try ArchiveRuntime.python(),
            ["-I", "-B", script.path, manifest.path], in: stage)
        let kind = String(decoding: data, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
        guard let actual = MailFormat(rawValue: kind) else {
            throw ExportError("Unrecognized mailbox format.")
        }
        return actual
    }

    static func loadDrop(_ provider: NSItemProvider, completion: @escaping (URL?) -> Void) {
        provider.loadDataRepresentation(forTypeIdentifier: UTType.fileURL.identifier) { data, _ in
            if let data, let url = URL(dataRepresentation: data, relativeTo: nil), url.isFileURL {
                DispatchQueue.main.async { completion(url) }
            } else {
                _ = provider.loadObject(ofClass: URL.self) { url, _ in
                    DispatchQueue.main.async { completion(url?.isFileURL == true ? url : nil) }
                }
            }
        }
    }
}

final class Converter: ObservableObject {
    @Published private(set) var from: MailFormat = .pst
    @Published var to: MailFormat = .zip
    @Published var packaging = "single"
    @Published var maximum = "1"
    @Published var unit = "GB"
    @Published private(set) var destination: URL = {
        if let saved = UserDefaults.standard.string(forKey: "conversionDestination"), !saved.isEmpty {
            return URL(fileURLWithPath: saved, isDirectory: true)
        }
        return FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first
            ?? FileManager.default.homeDirectoryForCurrentUser
    }()
    @Published private(set) var sources: [URL] = []
    @Published var busy = false

    var limit: Int64? {
        let canonical = maximum.trimmingCharacters(in: .whitespacesAndNewlines).replacingOccurrences(of: ",", with: ".")
        guard canonical.range(of: #"^[0-9]+(?:\.[0-9]+)?$"#, options: .regularExpression) != nil,
              let value = Decimal(string: canonical, locale: Locale(identifier: "en_US_POSIX")), value > 0 else { return nil }
        let bytes = value * Decimal(unit == "GB" ? 1_000_000_000 : 1_000_000)
        guard bytes >= 1, bytes <= Decimal(Int64.max) else { return nil }
        return NSDecimalNumber(decimal: bytes).int64Value
    }

    var ready: Bool { !sources.isEmpty && (packaging != "split" || limit != nil) }
    var selectedPackaging: String { to == .pst && packaging == "folder" ? "single" : packaging }

    @Published var hovering = false
    @Published var message = "Choose or drop an archive to begin."
    @Published var isError = false
    @Published var output: URL?
    @Published private(set) var pending: Export?

    func setSource(_ format: MailFormat) {
        guard !busy, pending == nil, from != format else { return }
        from = format
        clear()
        if to == format || !to.writable { to = format == .pst ? .zip : .pst }
        if to == .pst && packaging == "folder" { packaging = "single" }
    }

    func choose() {
        let panel = NSOpenPanel()
        panel.treatsFilePackagesAsDirectories = true
        panel.canChooseFiles = true
        panel.canChooseDirectories = true
        panel.allowsMultipleSelection = true
        if panel.runModal() == .OK { select(panel.urls) }
    }

    private func chooseDestination() -> URL? {
        let panel = NSOpenPanel()
        panel.message = "Choose where to save the converted mail."
        panel.prompt = "Use This Folder"
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.canCreateDirectories = true
        panel.directoryURL = destination
        return panel.runModal() == .OK ? panel.url : nil
    }

    func changeDestination() {
        guard !busy, let selected = chooseDestination() else { return }
        destination = selected
        UserDefaults.standard.set(selected.path, forKey: "conversionDestination")
    }

    func select(_ urls: [URL]) {
        guard !busy, pending == nil, !urls.isEmpty else { return }
        clear()
        busy = true
        message = "Checking mailbox formats…"
        DispatchQueue.global(qos: .userInitiated).async {
            do {
                let actual = try MailFormat.detect(urls)
                DispatchQueue.main.async {
                    self.busy = false
                    self.setSource(actual)
                    self.sources = Array(Set(urls)).sorted { $0.path < $1.path }
                    self.message = "Detected " + actual.name + " · " + String(self.sources.count) + " selected"
                }
            } catch {
                DispatchQueue.main.async { self.fail(error.localizedDescription) }
            }
        }
    }

    func clear() {
        sources = []
        message = "Choose or drop archives to begin."
        isError = false
        output = nil
    }

    func convert() {
        guard !busy, pending == nil, ready else { return }
        let root = destination
        var isDirectory: ObjCBool = false
        guard FileManager.default.fileExists(atPath: root.path, isDirectory: &isDirectory), isDirectory.boolValue else {
            fail("The destination folder is unavailable. Choose another folder.")
            return
        }
        let inputs = sources
        let actual = from
        let target = to
        let mode = selectedPackaging
        let bytes = mode == "split" ? (limit ?? 0) : 0
        let destinationAccess = root.startAccessingSecurityScopedResource()
        guard destinationAllowed(root) else {
            if destinationAccess { root.stopAccessingSecurityScopedResource() }
            fail("Choose a destination outside the source archives.")
            return
        }
        busy = true
        isError = false
        output = nil
        message = "Preparing \(inputs.count) archive(s)…"
        DispatchQueue.global(qos: .userInitiated).async {
            defer { if destinationAccess { root.stopAccessingSecurityScopedResource() } }
            do {
                let export = try ArchiveExport.prepareBatch(sources: inputs, from: actual, to: target,
                    packaging: mode, limit: bytes) {
                    DispatchQueue.main.async { self.message = "Converting and verifying output…" }
                }
                self.save(export, to: root)
            } catch {
                DispatchQueue.main.async { self.fail(error.localizedDescription) }
            }
        }
    }

    private func destinationAllowed(_ root: URL) -> Bool {
        let rootPath = root.resolvingSymlinksInPath().standardizedFileURL.path
        return !sources.contains {
            let input = $0.resolvingSymlinksInPath().standardizedFileURL.path
            return rootPath == input || rootPath.hasPrefix(input + "/")
        }
    }

    func retrySave() {
        guard !busy, let archive = pending, let root = chooseDestination() else { return }
        let access = root.startAccessingSecurityScopedResource()
        guard destinationAllowed(root) else {
            if access { root.stopAccessingSecurityScopedResource() }
            fail("Choose a destination outside the source archives.")
            return
        }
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
        busy = true
        message = "Reading dropped files…"
        let group = DispatchGroup()
        var urls: [URL] = []
        for provider in providers {
            group.enter()
            MailFormat.loadDrop(provider) { url in
                if let url { urls.append(url) }
                group.leave()
            }
        }
        group.notify(queue: .main) {
            self.busy = false
            if urls.count == providers.count { self.select(urls) }
            else { self.fail("Could not open all dropped archives.") }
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
                Text("Convert mail archives").font(.system(size: 27, weight: .bold))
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
                                if format == .pst && model.packaging == "folder" { model.packaging = "single" }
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
            VStack(alignment: .leading, spacing: 8) {
                Text("Output").font(.headline)
                Picker("Output", selection: $model.packaging) {
                    Text(model.to == .pst ? "Single PST" : "Single ZIP").tag("single")
                    Text("Limit file size").tag("split")
                    if model.to != .pst { Text("Uncompressed folder").tag("folder") }
                }
                .pickerStyle(.radioGroup)
                .labelsHidden()
                if model.packaging == "split" {
                    HStack {
                        TextField("Maximum size", text: $model.maximum)
                            .frame(width: 100)
                            .accessibilityLabel("Maximum size")
                        Picker("Unit", selection: $model.unit) {
                            Text("MB").tag("MB")
                            Text("GB").tag("GB")
                        }.pickerStyle(.radioGroup).horizontalRadioGroupLayout().labelsHidden()
                        Text(model.limit == nil ? "Enter a positive size." : "Maximum per output file")
                            .foregroundStyle(model.limit == nil ? .red : .secondary)
                    }
                }
            }
            .disabled(model.busy || model.pending != nil)
            VStack(spacing: 14) {
                Image(systemName: model.busy ? "gearshape.2" : "tray.and.arrow.down")
                    .font(.system(size: 36))
                    .foregroundStyle(Color.accentColor)
                    .accessibilityHidden(true)
                Text(model.busy ? "Working on your archives…" : model.sources.isEmpty ? "Drop mail files, folders or ZIPs" : "\(model.sources.count) selected")
                    .font(.headline)
                    .multilineTextAlignment(.center)
                if model.busy {
                    ProgressView().controlSize(.small)
                } else if model.pending != nil {
                    Button("Choose Another Folder…") { model.retrySave() }
                        .controlSize(.large)
                } else {
                    if !model.sources.isEmpty {
                        ScrollView {
                            VStack(alignment: .leading, spacing: 6) {
                                ForEach(model.sources, id: \.self) { source in
                                    HStack(spacing: 9) {
                                        Image(systemName: "doc")
                                            .foregroundStyle(.secondary)
                                            .accessibilityHidden(true)
                                        Text(source.lastPathComponent)
                                            .lineLimit(1)
                                            .truncationMode(.middle)
                                        Spacer(minLength: 0)
                                    }
                                    .frame(height: 22)
                                }
                            }
                            .frame(maxWidth: .infinity, alignment: .leading)
                        }
                        .frame(maxWidth: 350)
                        .frame(height: CGFloat(min(model.sources.count, 3)) * 28 - 6)
                        .padding(.horizontal, 12)
                    }
                    HStack(spacing: 8) {
                        Button("Choose Files…") { model.choose() }
                        if !model.sources.isEmpty {
                            Button("Clear") { model.clear() }
                            Button("Convert…") { model.convert() }
                                .keyboardShortcut(.defaultAction)
                                .disabled(!model.ready)
                        }
                    }
                    .controlSize(.large)
                }
            }
            .padding(.horizontal, 24)
            .padding(.vertical, 22)
            .frame(maxWidth: .infinity, minHeight: 180)
            .background(model.hovering ? Color.accentColor.opacity(0.13) : Color.accentColor.opacity(0.06))
            .overlay(RoundedRectangle(cornerRadius: 14).strokeBorder(Color.accentColor.opacity(0.42),
                      style: StrokeStyle(lineWidth: 1.4, dash: [6])))
            .clipShape(RoundedRectangle(cornerRadius: 14))
            .contentShape(Rectangle())
            .onDrop(of: [.fileURL], isTargeted: $model.hovering, perform: model.drop)

            HStack(alignment: .center, spacing: 10) {
                VStack(alignment: .leading, spacing: 4) {
                    Text("Destination folder").font(.headline)
                    Text(model.destination.path).font(.callout).foregroundStyle(.secondary)
                        .lineLimit(2).truncationMode(.middle).textSelection(.enabled)
                }
                Spacer(minLength: 8)
                Button("Change…") { model.changeDestination() }
                    .disabled(model.busy || model.pending != nil)
            }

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
            .frame(minWidth: 660, minHeight: 650)
        }
        .defaultSize(width: 1060, height: 760)
        .windowResizability(.contentMinSize)
    }
}
