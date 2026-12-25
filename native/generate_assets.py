"""Generate Swift payloads from the editable local backends at build time."""
import base64
import io
from pathlib import Path
import sys
import textwrap
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / 'Mailbox Converter Backend'
VENDOR = ROOT / 'native/vendor'


def generate(output: Path):
    output.mkdir(parents=True, exist_ok=True)
    members = [BACKEND / 'convert.py', BACKEND / 'write.mjs']
    members.extend(p for p in (BACKEND / 'writer').rglob('*') if p.is_file())
    entries = '\n'.join(
        f'        ("{p.relative_to(BACKEND).as_posix()}", "{base64.b64encode(p.read_bytes()).decode()}"),'
        for p in sorted(members)
    )
    (output / 'EmbeddedZipBackend.swift').write_text('''// Generated; edit the backend source instead.
import Foundation

enum EmbeddedZipBackend {
    static func install(at directory: URL) throws {
        let files = FileManager.default
        for (path, source) in contents {
            let target = directory.appendingPathComponent(path)
            try files.createDirectory(at: target.deletingLastPathComponent(), withIntermediateDirectories: true)
            guard let data = Data(base64Encoded: source) else {
                throw ExportError("The bundled converter is invalid.")
            }
            try data.write(to: target, options: .withoutOverwriting)
        }
    }

    private static let contents: [(String, String)] = [
''' + entries + '''
    ]
}
''')
    if not VENDOR.is_dir():
        raise SystemExit('Missing native/vendor; see docs/NATIVE_BUILD.md.')
    binary = io.BytesIO()
    with ZipFile(binary, 'w', compression=ZIP_DEFLATED, compresslevel=9) as package:
        package.write(BACKEND / 'formats.py', 'formats.py')
        package.write(BACKEND / 'batch.py', 'batch.py')
        package.write(BACKEND / 'detect.py', 'detect.py')
        for member in sorted(VENDOR.rglob('*')):
            relative = member.relative_to(VENDOR)
            if member.is_file() and '__pycache__' not in relative.parts and member.suffix != '.pyc':
                package.write(member, 'vendor/' + relative.as_posix())
    code = (BACKEND / 'preview.py').read_text() + '''

try:
    main(*sys.argv[1:])
except Exception as error:
    print(error, file=sys.stderr)
    sys.exit(1)
'''
    encoded = '\n'.join('    ' + line for line in textwrap.wrap(base64.b64encode(binary.getvalue()).decode(), 120))
    (output / 'EmbeddedArchiveAssets.swift').write_text('''// Generated; edit the backend source instead.
import Foundation

enum EmbeddedArchiveAssets {
    static func writePackage(to url: URL) throws {
        guard let data = Data(base64Encoded: package, options: .ignoreUnknownCharacters) else {
            throw ExportError("The archive package could not be read.")
        }
        try data.write(to: url, options: .withoutOverwriting)
    }

    static let previewSource = #"""
''' + '\n'.join('    ' + line for line in code.splitlines()) + '''
    """#

    private static let package = """
''' + encoded + '''
    """
}
''')


if __name__ == '__main__':
    generate(Path(sys.argv[1]))
