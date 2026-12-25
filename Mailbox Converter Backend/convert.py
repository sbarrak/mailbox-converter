"""Read EML messages directly from a local ZIP and pass them to the PST writer."""
import base64
from datetime import timezone
from email import policy
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import unicodedata
from zipfile import ZipFile

MAX_EML = 128 * 1024 * 1024
SEPARATOR = re.compile(rb'\r?\n\r?\n')
PARSER = BytesParser(policy=policy.default)


def addresses(mail, name):
    result = []
    for header in mail.get_all(name, []):
        for address in header.addresses:
            result.append((address.display_name, address.addr_spec))
    return result


def timestamp(value):
    try:
        date = parsedate_to_datetime(value)
        if date.tzinfo is None or date.year < 1601:
            return None
        return date.astimezone(timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError):
        return None


def attachment(part, index):
    mime = part.get_content_type()
    if mime == 'message/rfc822':
        payload = part.get_payload(decode=True)
        if payload is None and part.is_multipart() and len(part.get_payload()) == 1:
            payload = part.get_payload()[0].as_bytes(policy=policy.SMTP)
    else:
        payload = part.get_payload(decode=True)
    if payload is None or any(type(d).__name__.startswith('InvalidBase64') for d in part.defects):
        raise ValueError('an attachment could not be decoded')
    content_id = str(part.get('Content-ID', '')).strip('<> ')
    fallback = 'eml' if mime == 'message/rfc822' else mime.split('/')[-1]
    return {
        'name': part.get_filename() or f'attachment-{index}.{fallback}',
        'mime': mime,
        'data': base64.b64encode(payload).decode('ascii'),
        'contentId': content_id or None,
        'inline': bool(content_id or part.get_content_disposition() == 'inline'),
    }


def leaves(part):
    # Forwarded messages are attached as .eml files, including their own attachments.
    if part.is_multipart() and part.get_content_maintype() != 'message':
        for child in part.iter_parts():
            yield from leaves(child)
    else:
        yield part


def body_text(part):
    if part is None:
        return ''
    result = part.get_content(errors='replace')
    if any(type(d).__name__.startswith('InvalidBase64') for d in part.defects):
        raise ValueError('the message body could not be decoded')
    return result


def parse_message(raw):
    mail = PARSER.parsebytes(raw)
    if not list(mail.raw_items()):
        raise ValueError('no email headers were found')
    if any(type(d).__name__ in ('StartBoundaryNotFoundDefect', 'NoBoundaryInMultipartDefect', 'MultipartInvariantViolationDefect')
           for part in mail.walk() for d in part.defects):
        raise ValueError('a multipart message is structurally invalid')
    sender = addresses(mail, 'From') or addresses(mail, 'Sender') or [('', '')]
    recipients = [
        {'name': display or address, 'email': address, 'type': kind}
        for header, kind in (('To', 1), ('Cc', 2), ('Bcc', 3))
        for display, address in addresses(mail, header)
    ]
    end_of_headers = SEPARATOR.search(raw)
    raw_headers = raw[:end_of_headers.start()] if end_of_headers else raw
    plain = mail.get_body(('plain',))
    html = mail.get_body(('html',))
    kept = [part for part in leaves(mail) if part is not plain and part is not html]
    return {
        'subject': str(mail.get('Subject', '')),
        'body': body_text(plain),
        'html': body_text(html) if html is not None else None,
        'senderName': sender[0][0] or sender[0][1],
        'senderEmail': sender[0][1],
        'displayTo': str(mail.get('To', '')),
        'displayCc': str(mail.get('Cc', '')),
        'recipients': recipients,
        'sent': timestamp(str(mail.get('Date', ''))),
        'headers': raw_headers.decode('utf-8', errors='replace'),
        'messageId': str(mail.get('Message-ID', '')).strip(),
        'attachments': [attachment(part, i) for i, part in enumerate(kept, 1)],
    }


def inventory(archive):
    messages, folders, spellings = [], set(), {}
    for info in archive.infolist():
        name = info.filename
        while name.startswith('./'):
            name = name[2:]
        parts = name.rstrip('/').split('/')
        if not parts[0] or '__MACOSX' in parts or parts[-1].startswith('._'):
            continue
        is_message = not info.is_dir() and parts[-1].lower().endswith('.eml')
        if not info.is_dir() and not is_message:
            continue
        if any(p in ('', '.', '..') or '\\' in p or '\x00' in p for p in parts):
            raise ValueError(f'invalid path in ZIP: {name}')
        if stat.S_ISLNK(info.external_attr >> 16):
            raise ValueError(f'symbolic link in ZIP: {name}')
        directory = parts[:-1] if is_message else parts
        for i in range(1, len(directory) + 1):
            folder = '/'.join(directory[:i])
            key = unicodedata.normalize('NFC', folder).casefold()
            previous = spellings.setdefault(key, folder)
            if previous != folder:
                raise ValueError(f'folder names differ only by capitalization or Unicode spelling: {previous} and {folder}')
            folders.add(folder)
        if is_message:
            if info.file_size > MAX_EML:
                raise ValueError(f'{name} exceeds the 128 MiB per-message limit')
            messages.append(('/'.join(directory), info))
    if not messages:
        raise ValueError('the ZIP contains no .eml files')
    return messages, sorted(folders)


def convert(archive_path, output, node, name):
    # Ignore inherited options that could cause Node to load unrelated scripts.
    environment = {k: v for k, v in os.environ.items() if k not in ('NODE_OPTIONS', 'NODE_PATH')}
    script = Path(__file__).with_name('write.mjs')
    with ZipFile(archive_path) as archive:
        messages, folders = inventory(archive)
        with subprocess.Popen([node, str(script), output, name], stdin=subprocess.PIPE, env=environment) as writer:
            def send(record):
                writer.stdin.write(json.dumps(record, ensure_ascii=True).encode('ascii') + b'\n')

            try:
                for folder in folders:
                    send({'kind': 'folder', 'folder': folder})
                for folder, info in messages:
                    try:
                        raw = archive.read(info)
                        message = parse_message(raw)
                    except Exception as error:
                        raise ValueError(f'{info.filename}: {error}') from error
                    send({'kind': 'message', 'folder': folder, 'message': message})
                writer.stdin.close()
                if writer.wait() != 0:
                    raise RuntimeError('The PST writer could not finish the archive.')
            except BaseException:
                if writer.poll() is None:
                    writer.terminate()
                raise
    summary = Path(output) / 'summary.json'
    if json.loads(summary.read_text())['messages'] != len(messages):
        raise RuntimeError('The PST message count did not match the ZIP.')


if __name__ == '__main__':
    try:
        convert(*sys.argv[1:])
    except Exception as error:
        print(f'ZIP conversion failed: {error}', file=sys.stderr)
        sys.exit(1)
