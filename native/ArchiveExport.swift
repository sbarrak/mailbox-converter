import Darwin
import Foundation

enum ArchiveRuntime {
    static func python() throws -> URL {
        guard let path = ["/opt/homebrew/bin/python3.15", "/opt/homebrew/bin/python3", "/usr/bin/python3"]
            .first(where: FileManager.default.isExecutableFile(atPath:)) else {
            throw ExportError("The converter requires Python 3.")
        }
        return URL(fileURLWithPath: path)
    }

    static func staging(_ purpose: String) throws -> URL {
        let root = FileManager.default.temporaryDirectory
            .appendingPathComponent("Mail-\(purpose)-" + UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: false,
                                                attributes: [.posixPermissions: 0o700])
        return root
    }

    static func snapshot(_ source: URL, to target: URL) throws {
        let files = FileManager.default
        let state = try source.resourceValues(forKeys: [.isDirectoryKey, .isRegularFileKey, .isSymbolicLinkKey])
        if state.isSymbolicLink == true {
            throw ExportError("Mail archives cannot contain symbolic links.")
        }
        if state.isDirectory == true {
            try files.createDirectory(at: target, withIntermediateDirectories: false)
            for child in try files.contentsOfDirectory(at: source, includingPropertiesForKeys: nil) {
                try snapshot(child, to: target.appendingPathComponent(child.lastPathComponent))
            }
            return
        }
        guard state.isRegularFile == true else { throw ExportError("Choose a regular mail archive file.") }
        let cloned = source.withUnsafeFileSystemRepresentation { from in
            target.withUnsafeFileSystemRepresentation { to in clonefile(from, to, 0) == 0 }
        }
        if cloned { return }
        let input = try FileHandle(forReadingFrom: source)
        defer { try? input.close() }
        try Data().write(to: target, options: .withoutOverwriting)
        let output = try FileHandle(forWritingTo: target)
        defer { try? output.close() }
        while let data = try input.read(upToCount: 1024 * 1024), !data.isEmpty {
            try output.write(contentsOf: data)
        }
    }

    static func run(_ executable: URL, _ arguments: [String], in directory: URL) throws -> Data {
        let process = Process()
        let pipe = Pipe()
        process.executableURL = executable
        process.currentDirectoryURL = directory
        process.arguments = arguments
        process.standardOutput = pipe
        process.standardError = pipe
        try process.run()
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        if process.terminationStatus != 0 {
            let message = String(decoding: data, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
            throw ExportError(message.isEmpty ? "Conversion could not be completed. Exit status \(process.terminationStatus)." : String(message.suffix(900)))
        }
        return data
    }
}

enum ArchiveExport {
    static func prepare(source: URL, from: MailFormat, to: MailFormat, onProcessing: () -> Void) throws -> Export {
        if from == .zip, to == .pst {
            return try ZipExport.make().prepare(source: source, onProcessing: onProcessing)
        }
        let files = FileManager.default
        var extracted: Export?
        if from == .pst {
            guard let engine = Export.findEngine() else {
                throw ExportError("The PST conversion utility is unavailable.")
            }
            let result = try Export.prepare(source: source, engine: engine, onProcessing: onProcessing)
            if to == .zip { return result }
            extracted = result
        }
        defer {
            if let extracted { try? files.removeItem(at: extracted.temporaryFolder) }
        }

        let stage = try ArchiveRuntime.staging("Export")
        do {
            if let problem = extracted?.problem { throw ExportError(problem) }
            let input: URL
            if let extracted {
                input = extracted.messagesFolder
            } else {
                input = stage.appendingPathComponent("source")
                let access = source.startAccessingSecurityScopedResource()
                defer { if access { source.stopAccessingSecurityScopedResource() } }
                try ArchiveRuntime.snapshot(source, to: input)
            }
            onProcessing()
            let backend = stage.appendingPathComponent("backend", isDirectory: true)
            try files.createDirectory(at: backend, withIntermediateDirectories: false)
            try EmbeddedZipBackend.install(at: backend)
            let package = stage.appendingPathComponent("extra-formats.zip")
            try EmbeddedArchiveAssets.writePackage(to: package)
            _ = try ArchiveRuntime.run(URL(fileURLWithPath: "/usr/bin/unzip"),
                                       ["-q", package.path, "-d", backend.path], in: stage)
            let output = stage.appendingPathComponent("result", isDirectory: true)
            try files.createDirectory(at: output, withIntermediateDirectories: false)
            let sourceName = source.deletingPathExtension().lastPathComponent
            let node = to == .pst ? try ZipExport.make().node.path : ""
            let log = try ArchiveRuntime.run(try ArchiveRuntime.python(), [
                "-I", "-B", backend.appendingPathComponent("formats.py").path,
                from == .pst ? "eml-tree" : from.rawValue,
                to == .zip ? "eml" : to.rawValue, input.path, output.path, node, sourceName,
            ], in: stage)
            let metadata = try Data(contentsOf: stage.appendingPathComponent("summary.json"))
            let summary = try JSONDecoder().decode(Summary.self, from: metadata)
            var artifact: URL?
            if to == .pst {
                guard summary.file == "Mail.pst" else { throw ExportError("The conversion did not produce one PST.") }
                let pst = output.appendingPathComponent("Mail.pst")
                try ZipExport.verifyPST(pst)
                artifact = pst
            } else {
                var report = Data("Converted \(summary.messages) messages.\n".utf8)
                report.append(log)
                if let originalLog = extracted?.messagesFolder.appendingPathComponent("conversion-log.txt"),
                   let originalData = try? Data(contentsOf: originalLog) {
                    report.append(originalData)
                }
                try report.write(to: output.appendingPathComponent("conversion-log.txt"))
            }
            let folderName = sourceName + " " + to.name
            return Export(temporaryFolder: stage, messagesFolder: output,
                          name: artifact == nil ? folderName : sourceName,
                          count: summary.messages, skippedItems: summary.skipped + (extracted?.skippedItems ?? 0),
                          problem: nil, pstFile: artifact, undated: summary.undated)
        } catch {
            try? files.removeItem(at: stage)
            throw error
        }
    }

    static func prepareBatch(sources: [URL], from: MailFormat, to: MailFormat,
                             packaging: String, limit: Int64, onProcessing: () -> Void) throws -> Export {
        let files = FileManager.default
        let stage = try ArchiveRuntime.staging("Batch")
        let accessed = sources.filter { $0.startAccessingSecurityScopedResource() }
        defer { accessed.forEach { $0.stopAccessingSecurityScopedResource() } }
        do {
            let backend = stage.appendingPathComponent("backend")
            try files.createDirectory(at: backend, withIntermediateDirectories: false)
            try EmbeddedZipBackend.install(at: backend)
            let package = stage.appendingPathComponent("formats.zip")
            try EmbeddedArchiveAssets.writePackage(to: package)
            _ = try ArchiveRuntime.run(URL(fileURLWithPath: "/usr/bin/unzip"),
                                       ["-q", package.path, "-d", backend.path], in: stage)
            let output = stage.appendingPathComponent("result")
            try files.createDirectory(at: output, withIntermediateDirectories: false)
            let summaryURL = stage.appendingPathComponent("summary.json")
            let manifest = stage.appendingPathComponent("job.json")
            let node = to == .pst ? try ZipExport.make().node.path : ""
            let config: [String: Any] = [
                "sources": sources.map { $0.path }, "mode": from.rawValue,
                "target": to == .zip ? "eml" : to.rawValue,
                "output": output.path, "node": node,
                "engine": Export.findEngine()?.path ?? "", "packaging": packaging,
                "limit": limit, "summary": summaryURL.path
            ]
            try JSONSerialization.data(withJSONObject: config).write(to: manifest)
            onProcessing()
            _ = try ArchiveRuntime.run(try ArchiveRuntime.python(),
                ["-I", "-B", backend.appendingPathComponent("batch.py").path, manifest.path], in: stage)
            let summary = try JSONDecoder().decode(Summary.self, from: Data(contentsOf: summaryURL))
            let artifact = summary.file.map { output.appendingPathComponent($0) }
            let name = sources.count == 1 ? sources[0].deletingPathExtension().lastPathComponent : "Converted Mail"
            return Export(temporaryFolder: stage, messagesFolder: output,
                          name: artifact == nil ? name + " " + to.name : name,
                          count: summary.messages, skippedItems: summary.skipped, problem: nil,
                          pstFile: artifact, undated: summary.undated)
        } catch {
            try? files.removeItem(at: stage)
            throw error
        }
    }

    private struct Summary: Decodable {
        let messages: Int
        let skipped: Int
        let undated: Int
        let file: String?
    }
}
