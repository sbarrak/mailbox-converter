import SwiftUI
import AppKit
import UniformTypeIdentifiers

struct PreviewEntry: Decodable {
    let id: String
    let folder: String
    let filename: String
}

struct PreviewIndex: Decodable {
    let folders: [String]
    let entries: [PreviewEntry]
}

struct PreviewHeader: Decodable, Identifiable {
    let id: String
    let subject: String
    let sender: String
    let recipients: String
    let cc: String
    let date: String
    let filename: String
}

struct PreviewMessage: Decodable {
    let header: PreviewHeader
    let body: String
    let truncated: Bool
    let attachments: [String]
    let textOnly: Bool
}

struct PreviewFolder: Identifiable {
    let id: String
    let title: String
    let count: Int
    let children: [PreviewFolder]?
}

final class PreviewArchive {
    let location: URL
    let name: String
    let directory: URL
    let contents: URL
    let python: URL

    init(location: URL, format: MailFormat) throws {
        self.location = location
        name = location.lastPathComponent
        python = try ArchiveRuntime.python()
        let files = FileManager.default
        if format == .zip {
            let staging = try ArchiveRuntime.staging("Preview")
            let snapshot = staging.appendingPathComponent("mail.zip")
            do {
                let access = location.startAccessingSecurityScopedResource()
                defer { if access { location.stopAccessingSecurityScopedResource() } }
                try ArchiveRuntime.snapshot(location, to: snapshot)
            } catch {
                try? files.removeItem(at: staging)
                throw error
            }
            directory = staging
            contents = snapshot
        } else {
            let exported = try ArchiveExport.prepareBatch(sources: [location], from: format,
                to: .zip, packaging: "folder", limit: 0) {}
            if let problem = exported.problem {
                try? files.removeItem(at: exported.temporaryFolder)
                throw ExportError(problem)
            }
            directory = exported.temporaryFolder
            contents = exported.messagesFolder
            if let scratch = try? files.contentsOfDirectory(at: directory, includingPropertiesForKeys: nil) {
                for item in scratch where item.lastPathComponent != contents.lastPathComponent {
                    try? files.removeItem(at: item)
                }
            }
        }
    }

    deinit { try? FileManager.default.removeItem(at: directory) }

    func request<T: Decodable>(_ command: String, argument: String? = nil) throws -> T {
        var arguments = ["-I", "-B", "-c", EmbeddedArchiveAssets.previewSource, command, contents.path]
        if let argument { arguments.append(argument) }
        let data = try ArchiveRuntime.run(python, arguments, in: directory)
        return try JSONDecoder().decode(T.self, from: data)
    }
}

final class MailboxModel: ObservableObject {
    @Published private(set) var archive: PreviewArchive?
    @Published private(set) var folders: [PreviewFolder] = []
    @Published private(set) var entries: [PreviewEntry] = []
    @Published private(set) var headers: [PreviewHeader] = []
    @Published private(set) var detail: PreviewMessage?
    @Published private(set) var messageCount = 0
    @Published private(set) var page = 0
    @Published private(set) var loadingArchive = false
    @Published private(set) var loadingHeaders = false
    @Published private(set) var loadingMessage = false
    @Published private(set) var error: String?
    @Published private(set) var detailError: String?
    @Published var hovering = false
    @Published var importingArchive = false
    @Published var folder: String? { didSet { if folder != oldValue { selectFolder() } } }
    @Published var message: String? { didSet { if message != oldValue { selectMessage() } } }
    private var byFolder: [String: [PreviewEntry]] = [:]
    private var listRequest = UUID()
    private var detailRequest = UUID()
    private let pageSize = 80
    static let archiveHelp = "Open one archive at a time. ZIPs can contain EML messages or mailboxes of one supported type."
    static let archiveTypes: [UTType] = MailFormat.allCases.map { $0 == .maildir ? .folder : $0.contentType }

    var pageCount: Int { (entries.count + pageSize - 1) / pageSize }

    func picked(_ result: Result<URL, Error>) {
        switch result {
        case let .success(url): open(url)
        case let .failure(failure): error = failure.localizedDescription
        }
    }

    func drop(_ providers: [NSItemProvider]) -> Bool {
        guard !loadingArchive, !providers.isEmpty else { return false }
        guard providers.count == 1, let provider = providers.first else {
            error = "Drop one archive at a time."
            return true
        }
        MailFormat.loadDrop(provider) { url in
            if let url { self.open(url) }
            else { self.error = "Could not open the dropped archive." }
        }
        return true
    }

    private func open(_ location: URL) {
        guard !loadingArchive else { return }
        error = nil
        loadingArchive = true
        DispatchQueue.global(qos: .userInitiated).async {
            do {
                let format = try MailFormat.detect([location])
                guard format != .zip || location.pathExtension.lowercased() == "zip" else {
                    throw ExportError("For EML preview, select a ZIP containing the messages.")
                }
                let candidate = try PreviewArchive(location: location, format: format)
                let index: PreviewIndex = try candidate.request("index")
                let grouped = Dictionary(grouping: index.entries, by: \.folder)
                let tree = Self.makeFolders(index.folders, grouped: grouped)
                DispatchQueue.main.async {
                    self.archive = candidate
                    self.folders = tree
                    self.byFolder = grouped
                    self.messageCount = index.entries.count
                    let first = grouped.keys.sorted().first
                    self.loadingArchive = false
                    if self.folder == first { self.selectFolder() } else { self.folder = first }
                }
            } catch {
                DispatchQueue.main.async {
                    self.loadingArchive = false
                    self.error = "Could not open this archive. " + error.localizedDescription
                }
            }
        }
    }

    func close() {
        archive = nil
        byFolder = [:]
        folders = []
        folder = nil
        messageCount = 0
        error = nil
        selectFolder()
    }

    private static func makeFolders(_ paths: [String], grouped: [String: [PreviewEntry]]) -> [PreviewFolder] {
        var branches: [String: [String]] = [:]
        for path in paths {
            let parent = path.lastIndex(of: "/").map { String(path[..<$0]) } ?? ""
            branches[parent, default: []].append(path)
        }
        func branch(_ path: String) -> PreviewFolder {
            let children = (branches[path] ?? []).sorted().map(branch)
            return PreviewFolder(id: path, title: path.split(separator: "/").last.map(String.init) ?? "Top-level mail",
                                 count: grouped[path]?.count ?? 0, children: children.isEmpty ? nil : children)
        }
        var roots = (branches[""] ?? []).sorted().map(branch)
        if let top = grouped[""], !top.isEmpty {
            roots.insert(PreviewFolder(id: "", title: "Top-level mail", count: top.count, children: nil), at: 0)
        }
        return roots
    }

    private func selectFolder() {
        entries = folder.flatMap { byFolder[$0] } ?? []
        page = 0
        loadPage()
    }

    func turnPage(_ direction: Int) {
        let next = page + direction
        guard next >= 0, next < pageCount else { return }
        page = next
        loadPage()
    }

    private func loadPage() {
        listRequest = UUID()
        detailRequest = UUID()
        headers = []
        message = nil
        detail = nil
        detailError = nil
        loadingMessage = false
        loadingHeaders = false
        guard let archive, !entries.isEmpty else { return }
        let request = listRequest
        let identifiers = entries.dropFirst(page * pageSize).prefix(pageSize).map(\.id)
        guard let encoded = try? JSONEncoder().encode(identifiers),
              let parameter = String(data: encoded, encoding: .utf8) else { return }
        loadingHeaders = true
        DispatchQueue.global(qos: .userInitiated).async {
            let result = Result { () -> [PreviewHeader] in
                try archive.request("headers", argument: parameter)
            }
            DispatchQueue.main.async {
                guard self.listRequest == request else { return }
                self.loadingHeaders = false
                switch result {
                case let .success(values): self.headers = values
                case let .failure(failure): self.error = failure.localizedDescription
                }
            }
        }
    }

    private func selectMessage() {
        detailRequest = UUID()
        detail = nil
        detailError = nil
        loadingMessage = false
        guard let archive, let message else { return }
        let request = detailRequest
        loadingMessage = true
        DispatchQueue.global(qos: .userInitiated).async {
            let result = Result { () -> PreviewMessage in
                try archive.request("message", argument: message)
            }
            DispatchQueue.main.async {
                guard self.detailRequest == request else { return }
                self.loadingMessage = false
                switch result {
                case let .success(value): self.detail = value
                case let .failure(failure): self.detailError = failure.localizedDescription
                }
            }
        }
    }
}

struct MailboxView: View {
    @StateObject private var model = MailboxModel()

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 14) {
                VStack(alignment: .leading, spacing: 4) {
                    Text(model.archive?.name ?? "Mailbox Preview")
                        .font(.headline).lineLimit(1)
                    if model.archive != nil {
                        Text("\(model.messageCount.formatted()) messages in archive")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                }
                Spacer()
                if model.loadingArchive { ProgressView().controlSize(.small) }
                if model.archive != nil {
                    Button("Close Archive") { model.close() }.disabled(model.loadingArchive)
                }
                Image(systemName: "info.circle")
                    .foregroundStyle(.secondary)
                    .help(MailboxModel.archiveHelp)
                    .accessibilityLabel("Accepted archive formats")
                    .accessibilityHint(MailboxModel.archiveHelp)
                Button(model.archive == nil ? "Open Archive…" : "Open Another Archive…") {
                    model.importingArchive = true
                }
                .disabled(model.loadingArchive)
                .help(MailboxModel.archiveHelp)
            }
            .padding(14)
            Divider()
            if let error = model.error {
                Label(error, systemImage: "exclamationmark.circle").foregroundStyle(.red)
                    .font(.callout).lineLimit(3).padding(.horizontal, 14).padding(.vertical, 8)
            }
            if model.archive == nil {
                VStack(spacing: 12) {
                    Image(systemName: "tray.and.arrow.down").font(.system(size: 38)).foregroundStyle(Color.accentColor)
                    Text(model.loadingArchive ? "Opening archive…" : "Drop an archive to browse your mail").font(.title2.bold())
                    Text("Open a mailbox, Maildir folder or ZIP containing a single mail format.")
                        .foregroundStyle(.secondary).multilineTextAlignment(.center)
                }
                .padding(24)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                HSplitView {
                    folderList.frame(minWidth: 160, idealWidth: 220, maxWidth: 360)
                    messageList.frame(minWidth: 230, idealWidth: 300, maxWidth: 450)
                    messagePane.frame(minWidth: 290, maxWidth: .infinity, maxHeight: .infinity)
                }
                .frame(maxHeight: .infinity)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(model.hovering ? Color.accentColor.opacity(0.09) : Color.clear)
        .contentShape(Rectangle())
        .onDrop(of: [.fileURL], isTargeted: $model.hovering, perform: model.drop)
        .fileImporter(isPresented: $model.importingArchive, allowedContentTypes: MailboxModel.archiveTypes, onCompletion: model.picked)
    }

    private var folderList: some View {
        List(selection: $model.folder) {
            Section("Folders") {
                OutlineGroup(model.folders, children: \.children) { folder in
                    HStack {
                        Label(folder.title, systemImage: "folder").lineLimit(1)
                        Spacer(minLength: 4)
                        if folder.count > 0 {
                            Text(folder.count.formatted()).foregroundStyle(.secondary).font(.caption)
                        }
                    }
                    .tag(folder.id)
                    .help(folder.id.isEmpty ? "Messages at the top level" : folder.id)
                }
            }
        }
        .listStyle(.sidebar)
    }

    private var messageList: some View {
        VStack(spacing: 0) {
            if model.loadingHeaders {
                ProgressView("Reading message headers…")
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if model.headers.isEmpty {
                Text(model.folder == nil ? "Select a folder" : "No messages in this folder")
                    .foregroundStyle(.secondary).frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                List(model.headers, selection: $model.message) { item in
                    VStack(alignment: .leading, spacing: 5) {
                        Text(item.subject).font(.headline)
                        Text(item.sender.isEmpty ? item.filename : item.sender)
                            .font(.callout).foregroundStyle(.secondary)
                        if !item.date.isEmpty {
                            Text(item.date).font(.caption).foregroundStyle(.secondary)
                        }
                    }
                    .lineLimit(1)
                    .padding(.vertical, 4)
                    .tag(item.id)
                }
            }
            if model.pageCount > 1 {
                HStack {
                    Button("Previous") { model.turnPage(-1) }.disabled(model.page == 0 || model.loadingHeaders)
                    Spacer()
                    Text("\(model.page + 1) / \(model.pageCount)").font(.caption.monospacedDigit())
                    Spacer()
                    Button("Next") { model.turnPage(1) }
                        .disabled(model.page + 1 == model.pageCount || model.loadingHeaders)
                }
                .padding(8)
            }
        }
    }

    @ViewBuilder private var messagePane: some View {
        if model.loadingMessage {
            ProgressView("Opening message…")
        } else if let error = model.detailError {
            Text(error).foregroundStyle(.red).padding()
        } else if let detail = model.detail {
            ScrollView {
                VStack(alignment: .leading, spacing: 10) {
                    Text(detail.header.subject).font(.title2.bold())
                    if !detail.header.sender.isEmpty { Text("From: " + detail.header.sender) }
                    if !detail.header.recipients.isEmpty { Text("To: " + detail.header.recipients) }
                    if !detail.header.cc.isEmpty { Text("Cc: " + detail.header.cc) }
                    if !detail.header.date.isEmpty { Text(detail.header.date).foregroundStyle(.secondary) }
                    if !detail.attachments.isEmpty {
                        Divider()
                        ForEach(Array(detail.attachments.enumerated()), id: \.offset) { _, name in
                            Label(name, systemImage: "paperclip").font(.callout)
                        }
                    }
                    Divider()
                    if detail.textOnly {
                        Text("Text preview of HTML email").font(.caption).foregroundStyle(.secondary)
                    }
                    Text(detail.body.isEmpty ? "(No text body)" : detail.body)
                        .font(.body)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    if detail.truncated {
                        Text("Preview shortened for this long message.").foregroundStyle(.secondary)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .textSelection(.enabled)
                .padding(20)
            }
        } else {
            VStack(spacing: 8) {
                Image(systemName: "envelope.open").font(.largeTitle)
                Text("Select a message to preview")
            }
            .foregroundStyle(.secondary)
        }
    }
}
