"""Browse EML files from ZIP containers or private archive exports."""
import os
from contextlib import contextmanager
from email import policy
from email.parser import BytesParser, BytesHeaderParser
from html.parser import HTMLParser
import json
from pathlib import Path, PurePosixPath
import stat
import sys
from zipfile import ZipFile

HEADER_LIMIT = 256 * 1024
MESSAGE_LIMIT = 128 * 1024 * 1024
TEXT_LIMIT = 300000


def visible(info):
    name = info.filename
    if name.startswith('/') or '\\' in name or stat.S_ISLNK(info.external_attr >> 16):
        return None
    name = name.removeprefix('./').rstrip('/')
    parts = name.split('/')
    if any(p in ('.', '..', '', '__MACOSX') or p.startswith('._') for p in parts):
        return None
    if info.is_dir() or name.lower().endswith('.eml'):
        return parts
    return None


def index(archive):
    if isinstance(archive, Path):
        folders, entries = [], []
        for directory, _, files in os.walk(archive):
            folder = Path(directory).relative_to(archive).as_posix()
            folder = '' if folder == '.' else folder
            if folder:
                folders.append(folder)
            for name in files:
                if name.lower().endswith('.eml') and not name.startswith('._'):
                    identifier = (Path(directory) / name).relative_to(archive).as_posix()
                    entries.append({'id': identifier, 'folder': folder, 'filename': name})
        if not entries:
            raise ValueError('The archive contains no email messages.')
        entries.sort(key=lambda entry: entry['filename'].casefold(), reverse=True)
        return {'folders': sorted(folders), 'entries': entries}
    folders = set()
    entries = []
    for i, info in enumerate(archive.infolist()):
        parts = visible(info)
        if not parts:
            continue
        levels = len(parts) if info.is_dir() else len(parts) - 1
        for end in range(1, levels + 1):
            folders.add('/'.join(parts[:end]))
        if not info.is_dir():
            filename = parts[-1]
            entries.append({'id': str(i), 'folder': '/'.join(parts[:-1]), 'filename': filename})
    if not entries:
        raise ValueError('The ZIP contains no EML messages.')
    entries.sort(key=lambda entry: entry['filename'].casefold(), reverse=True)
    return {'folders': sorted(folders), 'entries': entries}


@contextmanager
def message_file(archive, identifier):
    if isinstance(archive, Path):
        path = (archive / identifier).resolve()
        if not path.is_relative_to(archive.resolve()) or not path.is_file() or path.suffix.lower() != '.eml':
            raise ValueError('The selected message is no longer available.')
        with path.open('rb') as source:
            yield source, path.name, path.stat().st_size
        return
    i = int(identifier)
    items = archive.infolist()
    if i < 0 or i >= len(items) or not visible(items[i]) or items[i].is_dir():
        raise ValueError('The selected message is no longer available.')
    info = items[i]
    with archive.open(info) as source:
        yield source, PurePosixPath(info.filename).name, info.file_size


def header_fields(message, i, filename):
    def value(name, length=900):
        try:
            return ' '.join(str(message.get(name, '')).split())[:length]
        except (ValueError, TypeError):
            return ''
    return {
        'id': i, 'subject': value('Subject') or '(No subject)',
        'sender': value('From'), 'recipients': value('To'),
        'cc': value('Cc'), 'date': value('Date'), 'filename': filename,
    }


def headers(archive, identifiers):
    result = []
    for i in identifiers:
        with message_file(archive, i) as (source, filename, _):
            data = bytearray()
            while len(data) < HEADER_LIMIT:
                line = source.readline(HEADER_LIMIT - len(data))
                if line in (b'', b'\r\n', b'\n', b'\r'):
                    break
                data.extend(line)
        result.append(header_fields(BytesHeaderParser(policy=policy.default).parsebytes(data), i, filename))
    return result


class BodyText(HTMLParser):
    blocks = {'p', 'div', 'br', 'tr', 'li', 'blockquote', 'hr', 'h1', 'h2', 'h3', 'section', 'pre'}
    hidden = {'style', 'script', 'head', 'title', 'template', 'noscript'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.output = []
        self.ignored = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.hidden:
            self.ignored += 1
        if not self.ignored and tag in self.blocks:
            self.output.append('\n')

    def handle_endtag(self, tag):
        if tag in self.hidden:
            self.ignored = max(0, self.ignored - 1)
        if not self.ignored and tag in self.blocks:
            self.output.append('\n')

    def handle_data(self, data):
        if not self.ignored:
            self.output.append(data)


def detail(archive, i):
    with message_file(archive, i) as (source, filename, size):
        if size > MESSAGE_LIMIT:
            raise ValueError('This message is too large to preview.')
        mail = BytesParser(policy=policy.default).parse(source)
    plain = mail.get_body(('plain',))
    html = mail.get_body(('html',))
    part = plain if plain is not None else html
    if part is not None:
        raw = part.get_payload(decode=True) or b''
        try:
            text = raw.decode(part.get_content_charset() or 'utf-8', 'replace')
        except LookupError:
            text = raw.decode('utf-8', 'replace')
        if part is html:
            sanitizer = BodyText()
            sanitizer.feed(text)
            text = ''.join(sanitizer.output)
            text = '\n'.join(line.strip() for line in text.splitlines())
    else:
        text = ''
    attachments = []
    for child in mail.walk():
        name = child.get_filename()
        if name or child.get_content_disposition() == 'attachment':
            attachments.append(name or child.get_content_type())
    return {'header': header_fields(mail, i, filename),
            'body': text[:TEXT_LIMIT].strip(), 'truncated': len(text) > TEXT_LIMIT,
            'attachments': attachments, 'textOnly': part is not None and part is html}


def main(mode, path, argument=None):
    def run(archive):
        if mode == 'index':
            return index(archive)
        if mode == 'headers':
            return headers(archive, json.loads(argument))
        if mode == 'message':
            return detail(archive, argument)
        raise ValueError('Unknown preview operation.')

    source = Path(path)
    if source.is_dir():
        value = run(source)
    else:
        with ZipFile(source) as archive:
            value = run(archive)
    print(json.dumps(value, ensure_ascii=True))
