import Darwin
import Foundation

struct ZipExport {
    let python: URL
    let node: URL
    static func make() throws -> ZipExport {
        let files = FileManager.default
        guard let python = ["/opt/homebrew/bin/python3", "/usr/bin/python3"]
            .first(where: files.isExecutableFile(atPath:)),
            files.isExecutableFile(atPath: "/opt/homebrew/bin/node") else {
            throw ExportError("ZIP to PST requires Python 3 and Node.js. Install them with Homebrew: brew install python node.")
        }
        return ZipExport(python: URL(fileURLWithPath: python),
                         node: URL(fileURLWithPath: "/opt/homebrew/bin/node"))
    }

    func prepare(source: URL, onProcessing: () -> Void) throws -> Export {
        let files = FileManager.default
        let staging = files.temporaryDirectory.appendingPathComponent("Mailbox-Converter-" + UUID().uuidString, isDirectory: true)
        try files.createDirectory(at: staging, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        do {
            let input = staging.appendingPathComponent("source.zip")
            let access = source.startAccessingSecurityScopedResource()
            defer { if access { source.stopAccessingSecurityScopedResource() } }
            guard try source.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile == true else {
                throw ExportError("Choose a ZIP file containing EML messages.")
            }
            let cloned = source.withUnsafeFileSystemRepresentation { from in
                input.withUnsafeFileSystemRepresentation { to in
                    Darwin.clonefile(from, to, 0) == 0
                }
            }
            if !cloned { try files.copyItem(at: source, to: input) }
            let backend = staging.appendingPathComponent("converter", isDirectory: true)
            try EmbeddedZipBackend.install(at: backend)
            let entryPoint = backend.appendingPathComponent("convert.py")
            onProcessing()

            let output = staging.appendingPathComponent("archive", isDirectory: true)
            try files.createDirectory(at: output, withIntermediateDirectories: false)
            let logURL = output.appendingPathComponent("conversion-log.txt")
            try Data().write(to: logURL)
            let log = try FileHandle(forWritingTo: logURL)
            defer { try? log.close() }
            let name = source.deletingPathExtension().lastPathComponent
            let process = Process()
            process.executableURL = python
            process.currentDirectoryURL = staging
            process.arguments = ["-I", "-B", entryPoint.path, input.path, output.path, node.path, name]
            process.standardOutput = log
            process.standardError = log
            try process.run()
            process.waitUntilExit()
            if process.terminationStatus != 0 {
                let text = String(decoding: try Data(contentsOf: logURL), as: UTF8.self)
                    .trimmingCharacters(in: .whitespacesAndNewlines)
                let detail = text.isEmpty ? "The converter exited with status \(process.terminationStatus)." : String(text.suffix(650))
                throw ExportError(detail)
            }

            let summaryURL = output.appendingPathComponent("summary.json")
            let summary = try JSONDecoder().decode(Summary.self, from: Data(contentsOf: summaryURL))
            let archives = try files.contentsOfDirectory(at: output, includingPropertiesForKeys: nil)
                .filter { $0.pathExtension.lowercased() == "pst" }
            guard summary.messages > 0, archives.count == 1, let archive = archives.first else {
                throw ExportError("The converter did not produce exactly one PST file.")
            }
            try Self.verifyPST(archive)
            let description = "Converted \(summary.messages) messages into one PST file.\n"
                + (summary.undated == 0 ? "" : "\(summary.undated) messages lacked a usable Date header. Their PST dates were set to 1970-01-01 UTC.\n")
            try log.seekToEnd()
            try log.write(contentsOf: Data(description.utf8))
            try files.removeItem(at: summaryURL)
            try files.removeItem(at: input)
            return Export(temporaryFolder: staging, messagesFolder: output, name: name,
                          count: summary.messages, skippedItems: 0, problem: nil,
                          pstFile: archive, undated: summary.undated)
        } catch {
            try? files.removeItem(at: staging)
            throw error
        }
    }

    static func verifyPST(_ archive: URL) throws {
        let reader = try FileHandle(forReadingFrom: archive)
        defer { try? reader.close() }
        guard let header = try reader.read(upToCount: 192), header.count == 192,
              header.prefix(4) == Data("!BDN".utf8) else {
            throw ExportError("The output file did not have a valid PST header.")
        }
        let expectedSize = header[184..<192].enumerated().reduce(UInt64(0)) {
            $0 | (UInt64($1.element) << (8 * $1.offset))
        }
        guard let actualSize = try archive.resourceValues(forKeys: [.fileSizeKey]).fileSize,
              expectedSize == actualSize else {
            throw ExportError("The PST file is incomplete.")
        }
    }

    private struct Summary: Decodable {
        let messages: Int
        let undated: Int
    }
}
