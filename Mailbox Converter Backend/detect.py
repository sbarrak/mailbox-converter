"""Read-only format probing for the desktop conversion views."""
import json
import os
from pathlib import Path
import stat
import sys
import unicodedata
from zipfile import ZipFile, is_zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from formats import safe_parts, PARSER

LABEL = {'zip': 'EML', 'maildir': 'Maildir'}


def one(kinds):
    if not kinds:
        raise ValueError('No supported mail found. Choose a mailbox or ZIP containing mail.')
    if len(kinds) > 1:
        names = ', '.join(sorted(LABEL.get(k, k.upper()) for k in kinds))
        raise ValueError(f'Mixed mail formats ({names}). Separate them into one batch per format.')
    return next(iter(kinds))


def probe_file(name, header):
    suffix = Path(name).suffix.lower()
    if header.startswith(b'!BDN'):
        # Both Outlook store types share this signature. Use the suffix to disambiguate.
        return 'ost' if suffix == '.ost' else 'pst'
    if header.startswith(bytes.fromhex('d0cf11e0a1b11ae1')) and suffix == '.msg':
        return 'msg'
    if header.startswith(b'From '):
        return 'mbox'
    if suffix == '.eml' and PARSER.parsebytes(header, headersonly=True).keys():
        return 'zip'
    raise ValueError('Unrecognized mail content. Check the file format and try again.')


def members(archive):
    """Return type and safe logical paths. Never extract user-provided paths."""
    entries = []
    kinds = set()
    seen = set()
    for info in archive.infolist():
        name = info.filename
        if '/cur/' in '/' + name or '/new/' in '/' + name:
            name = name.replace(':2,', '_2,')
        parts = safe_parts(name)
        if '__MACOSX' in parts or parts[-1].startswith('._'):
            continue
        if stat.S_ISLNK(info.external_attr >> 16) or info.flag_bits & 1:
            raise ValueError('Encrypted ZIP entries and symbolic links are unsupported.')
        if info.is_dir():
            continue
        if parts[-1] in ('.DS_Store', 'Thumbs.db'):
            continue
        if 'Accounts' in parts and 'com.microsoft.__Messages' in parts:
            kinds.add('olm-tree')
            continue
        suffix = Path(parts[-1]).suffix.lower()
        if len(parts) >= 2 and parts[-2] in ('cur', 'new') and suffix not in ('.eml', '.pst', '.ost', '.msg', '.mbox', '.olm', '.zip'):
            kind = 'maildir'
        elif suffix in ('.pst', '.ost', '.msg', '.eml', '.mbox', '.olm'):
            kind = 'zip' if suffix == '.eml' else suffix[1:]
        elif parts[-1] == 'mbox':
            kind = 'mbox'
        elif suffix == '.zip':
            raise ValueError('Nested ZIPs are unsupported. Select the inner archives directly.')
        else:
            continue
        key = unicodedata.normalize('NFC', '/'.join(parts)).casefold()
        if key in seen:
            raise ValueError('Duplicate paths in ZIP. Give each mailbox a distinct path.')
        seen.add(key)
        kinds.add(kind)
        entries.append((parts, info))
    kind = one(kinds)
    if kind == 'olm-tree':
        return kind, []
    # Probe one representative per ZIP. The actual readers check each member at conversion.
    parts, info = entries[0]
    if kind != 'olm':
        with archive.open(info) as stream:
            header = stream.read(8192)
            if kind == 'maildir' and not PARSER.parsebytes(header, headersonly=True).keys():
                raise ValueError('Unreadable Maildir message in ZIP.')
            if kind != 'maildir' and probe_file(parts[-1], header) != kind:
                raise ValueError('ZIP member content does not match its format.')
    return kind, entries


def folder_mailboxes(path):
    """Find mailbox files in an enclosing directory without following links."""
    found = []
    for base, dirs, files in os.walk(path, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not d.startswith('.') and not (Path(base) / d).is_symlink())
        for name in sorted(files):
            item = Path(base) / name
            if item.is_symlink() or name.startswith('.'):
                continue
            if (name == 'mbox' and Path(base).suffix.lower() == '.mbox') or item.suffix.lower() == '.mbox':
                found.append(item)
    return found


def detect(path):
    path = Path(path)
    state = path.lstat()
    if stat.S_ISLNK(state.st_mode) or getattr(state, 'st_file_attributes', 0) & 0x400:
        raise ValueError('Choose original archives without links or junctions.')
    if path.is_dir():
        if (path / 'mbox').is_file() and not (path / 'mbox').is_symlink():
            return detect(path / 'mbox')
        kinds = set()
        boxes = folder_mailboxes(path)
        for box in boxes:
            kinds.add(detect(box))
        for _, dirs, _ in os.walk(path, followlinks=False):
            if {'cur', 'new', 'tmp'} <= set(dirs):
                kinds.add('maildir')
        if kinds:
            return one(kinds)
        raise ValueError('Folder contains no recognized Maildir or MBOX package.')
    if not stat.S_ISREG(state.st_mode):
        raise ValueError('Select regular mail files.')
    if is_zipfile(path):
        with ZipFile(path) as archive:
            kind, _ = members(archive)
            return 'olm' if kind == 'olm-tree' else kind
    with path.open('rb') as stream:
        return probe_file(path.name, stream.read(8192))


def detect_all(paths):
    return one({detect(p) for p in paths})


if __name__ == '__main__':
    try:
        print(detect_all(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))))
    except ValueError as exc:
        sys.exit(str(exc))
    except Exception:
        sys.exit('Could not inspect the selected archive. Check its contents and permissions.')
