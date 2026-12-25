import Foundation

struct Export {
    let temporaryFolder: URL
    let messagesFolder: URL
    let name: String
    let count: Int
    let skippedItems: Int
    let problem: String?
    var pstFile: URL? = nil
    var undated = 0

    static let installedEngine = URL(fileURLWithPath: "/opt/homebrew/bin/readpst")

    static func findEngine() -> URL? {
        let main = Bundle.main
        let besideExecutable = main.executableURL?.deletingLastPathComponent()
            .deletingLastPathComponent().appendingPathComponent("Helpers/readpst")
        let inBundle = main.bundleURL.appendingPathComponent("Contents/Helpers/readpst")
        return [besideExecutable, inBundle, installedEngine].compactMap { $0 }
            .first { FileManager.default.isExecutableFile(atPath: $0.path) }
    }

    static func prepare(source: URL, engine: URL, onProcessing: () -> Void) throws -> Export {
        let files = FileManager.default
        let staging = files.temporaryDirectory.appendingPathComponent("Mailbox-Converter-" + UUID().uuidString, isDirectory: true)
        try files.createDirectory(at: staging, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        do {
            let input = staging.appendingPathComponent("source.pst")
            let access = source.startAccessingSecurityScopedResource()
            defer { if access { source.stopAccessingSecurityScopedResource() } }
            do {
                try files.copyItem(at: source, to: input)
            } catch {
                throw ExportError("Could not read \(source.lastPathComponent) into the app’s temporary folder. \(error.localizedDescription)")
            }

            onProcessing()
            let output = staging.appendingPathComponent("messages", isDirectory: true)
            try files.createDirectory(at: output, withIntermediateDirectories: false)
            let logURL = output.appendingPathComponent("conversion-log.txt")
            try Data().write(to: logURL)
            let log = try FileHandle(forWritingTo: logURL)
            defer { try? log.close() }
            func run(_ executable: URL) throws -> (reason: Process.TerminationReason, status: Int32) {
                let process = Process()
                process.executableURL = executable
                process.currentDirectoryURL = staging
                process.arguments = ["-e", "-8", "-t", "e", "-o", output.path, input.path]
                process.standardOutput = log
                process.standardError = log
                try process.run()
                process.waitUntilExit()
                return (process.terminationReason, process.terminationStatus)
            }
            var completion = try run(engine)
            if completion.reason == .uncaughtSignal, completion.status == 9,
               try log.offset() == 0, engine != installedEngine, files.isExecutableFile(atPath: installedEngine.path) {
                try log.write(contentsOf: Data("macOS stopped the bundled converter at launch. Retrying with the installed copy of readpst.\n".utf8))
                completion = try run(installedEngine)
            }
            try files.removeItem(at: input)

            let enumeration = files.enumerator(at: output, includingPropertiesForKeys: [.isRegularFileKey])
            var count = 0
            while let item = enumeration?.nextObject() as? URL {
                if item.pathExtension.lowercased() == "eml",
                   try item.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile == true {
                    count += 1
                }
            }

            let logText = String(decoding: try Data(contentsOf: logURL), as: UTF8.self)
            let skippedPattern = try NSRegularExpression(pattern: #"([0-9]+) items skipped"#)
            let skipped = skippedPattern.matches(in: logText, range: NSRange(logText.startIndex..., in: logText))
                .compactMap { Range($0.range(at: 1), in: logText).flatMap { Int(logText[$0]) } }
                .reduce(0, +)
            let reportedWriteFailure = logText.range(
                of: #"(?im)^.*(?:permission denied|could not open (?:file|output)|cannot open (?:file|output)|no space left on device).*$"#,
                options: .regularExpression
            ) != nil
            let problem: String?
            if completion.status != 0 || reportedWriteFailure {
                let status = completion.reason == .uncaughtSignal ? "signal \(completion.status)" : "exit status \(completion.status)"
                problem = "The converter reported an error (\(status)). See conversion-log.txt for details."
            } else if count == 0 {
                problem = "The converter found no email messages. See conversion-log.txt for details."
            } else {
                problem = nil
            }
            return Export(
                temporaryFolder: staging, messagesFolder: output,
                name: source.deletingPathExtension().lastPathComponent,
                count: count, skippedItems: skipped, problem: problem
            )
        } catch {
            try? files.removeItem(at: staging)
            throw error
        }
    }

    func save(to root: URL) throws -> URL {
        let files = FileManager.default
        var number = 1
        while true {
            let basename = number == 1 ? name : "\(name) (\(number))"
            let item = root.appendingPathComponent(basename, isDirectory: pstFile == nil)
            let destination = pstFile.map { item.appendingPathExtension($0.pathExtension) } ?? item
            do {
                try files.moveItem(at: pstFile ?? messagesFolder, to: destination)
                try? files.removeItem(at: temporaryFolder)
                return destination
            } catch let error as NSError where error.domain == NSCocoaErrorDomain && error.code == NSFileWriteFileExistsError {
                number += 1
            } catch {
                throw ExportError("Could not save to \(root.path). \(error.localizedDescription)")
            }
        }
    }
}

struct ExportError: LocalizedError {
    let detail: String
    init(_ detail: String) { self.detail = detail }
    var errorDescription: String? { detail }
}
