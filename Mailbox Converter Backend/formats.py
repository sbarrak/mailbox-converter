"""Local mail migration through MIME messages, with one bounded message at a time."""
from contextlib import contextmanager
from datetime import datetime, timezone
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser, Parser
from email.utils import formataddr, format_datetime
import json
import mailbox
import mimetypes
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import unicodedata
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT), str(ROOT / 'vendor')]
from convert import inventory, parse_message, MAX_EML

PARSER = BytesParser(policy=policy.default)


def safe_parts(name):
    if name.startswith('/') or '\\' in name:
        raise ValueError('The archive contains an invalid member path.')
    parts = name.removeprefix('./').rstrip('/').split('/')
    if any(p in ('', '.', '..') or re.search(r'[<>:"|?*\x00-\x1f]', p)
           or p.endswith((' ', '.'))
           or re.fullmatch(r'(?i)(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])', p.split('.')[0])
           for p in parts):
        raise ValueError('The archive contains an invalid member path.')
    return tuple(parts)


def folder_name(value):
    name = str(value).strip().replace('/', '_').replace('\\', '_').replace('\0', '')
    return name if name and name not in ('.', '..') else 'Untitled'


def raw_file(path):
    if path.stat().st_size > MAX_EML:
        raise ValueError(f'{path.name} exceeds the 128 MiB message limit.')
    return path.read_bytes()


def zip_eml(source):
    with ZipFile(source) as archive:
        messages, folders = inventory(archive)
        for folder in folders:
            yield tuple(folder.split('/')), None
        for folder, info in messages:
            yield tuple(folder.split('/')) if folder else (), archive.read(info)


def mbox_mail(source):
    if source.is_dir():
        source = source / 'mbox'
    if not source.is_file() or source.stat().st_size == 0:
        return
    with source.open('rb') as f:
        if not f.read(5).startswith(b'From '):
            raise ValueError('This MBOX does not begin with a mailbox message separator.')
    box = mailbox.mbox(str(source), create=False)
    try:
        for key in box.iterkeys():
            raw = box.get_bytes(key)
            raw = re.sub(rb'^>(>*From )', rb'\1', raw, flags=re.MULTILINE)
            yield (), raw
    finally:
        box.close()


def eml_tree(source):
    for path, directories, files in os.walk(source):
        directories.sort(key=str.casefold)
        base = Path(path)
        folder = base.relative_to(source).parts
        if folder:
            yield folder, None
        for name in sorted(files, key=str.casefold):
            if name.lower().endswith('.eml') and not name.startswith('._'):
                yield folder, raw_file(base / name)


def maildir_mail(source):
    def walk(directory, folder):
        present = all((directory / part).is_dir() for part in ('cur', 'new', 'tmp'))
        if present:
            yield folder, None
            for part in ('cur', 'new'):
                for path in sorted((directory / part).iterdir()):
                    if path.is_file() and not path.name.startswith('.'):
                        yield folder, raw_file(path)
        for path in sorted(directory.iterdir()):
            if not path.is_dir() or (present and path.name in ('cur', 'new', 'tmp')):
                continue
            if path.name.startswith('.'):
                if not (path / 'cur').is_dir():
                    continue
                child = tuple(filter(None, path.name[1:].split('.')))
            else:
                child = (path.name,)
            yield from walk(path, folder + child)
    yield from walk(source, ())


def outlook_msg(source):
    from aspose.email_foss.msg import MapiMessage
    yield (), MapiMessage.from_file(source).to_email_message().as_bytes(policy=policy.SMTP)


def outlook_mac(source, extracted):
    from olm_support.builder import build_email_message
    from olm_support.parser import parse_message_file

    with ZipFile(source) as archive:
        for info in archive.infolist():
            parts = safe_parts(info.filename)
            if '__MACOSX' in parts or parts[-1].startswith('._'):
                continue
            if stat.S_ISLNK(info.external_attr >> 16):
                raise ValueError('The OLM contains a symbolic link.')
            path = extracted.joinpath(*parts)
            if info.is_dir():
                path.mkdir(parents=True, exist_ok=True)
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as src, path.open('xb') as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
    accounts = extracted / 'Accounts'
    if not accounts.is_dir():
        options = [p for p in extracted.glob('*/Accounts') if p.is_dir()]
        if len(options) != 1:
            raise ValueError('This OLM does not contain a recognizable Outlook Accounts tree.')
        accounts = options[0]

    for account in sorted(p for p in accounts.iterdir() if p.is_dir()):
        mail = account / 'com.microsoft.__Messages'
        if not mail.is_dir():
            continue
        for path, dirs, files in os.walk(mail):
            dirs[:] = sorted(d for d in dirs if d != 'com.microsoft.__Attachments' and not d.startswith('.'))
            base = Path(path)
            folders = (account.name,) + base.relative_to(mail).parts
            yield folders, None
            for name in sorted(files):
                file = base / name
                if name.startswith('message_') and file.suffix.lower() in ('.xml', '.olk15message'):
                    message = parse_message_file(str(file))
                    yield folders, build_email_message(message).as_bytes(policy=policy.SMTP)


def clean_address(name, address):
    clean = lambda value: ' '.join((value or '').split())
    return formataddr((clean(name), clean(address))) if address else ''


def pff_to_email(message):
    email = EmailMessage(policy=policy.SMTP)
    if message.transport_headers:
        original = Parser(policy=policy.default).parsestr(message.transport_headers)
        blocked = {'content-type', 'content-transfer-encoding', 'content-disposition', 'content-length', 'mime-version'}
        for name, _ in original.raw_items():
            lower = name.lower()
            if lower in blocked or lower.startswith('content-') or name in email:
                continue
            email[name] = str(original[name])
    fallback = {'Subject': message.subject,
                'From': clean_address(message.sender_name, message.sender_email),
                'Message-ID': message.internet_message_id}
    if message.delivery_time:
        date = message.delivery_time
        fallback['Date'] = format_datetime(date if date.tzinfo else date.replace(tzinfo=timezone.utc))
    for kind in ('to', 'cc', 'bcc'):
        fallback[kind.title()] = ', '.join(filter(None, (
            clean_address(r.name, r.email) for r in message.recipients if r.recipient_type == kind
        )))
    for name, value in fallback.items():
        if value and name not in email:
            email[name] = value
    if message.body_html and not message.body_text:
        email.set_content(message.body_html, subtype='html')
    else:
        email.set_content(message.body_text or '')
        if message.body_html:
            email.add_alternative(message.body_html, subtype='html')
    if message.body_rtf and not (message.body_html or message.body_text):
        email.add_attachment(message.body_rtf, maintype='application', subtype='rtf', filename='message-body.rtf')
    for index, item in enumerate(message.attachments, 1):
        name = item.filename or f'attachment-{index}'
        if item.embedded_message:
            email.add_attachment(pff_to_email(item.embedded_message), filename=item.filename or f'{name}.eml')
            continue
        mime = item.mime_type or mimetypes.guess_type(name)[0] or 'application/octet-stream'
        main, _, sub = mime.split(';', 1)[0].partition('/')
        if not sub:
            main, sub = 'application', 'octet-stream'
        data = item.data if isinstance(item.data, bytes) else item.data.read_bytes()
        email.add_attachment(data, maintype=main, subtype=sub, filename=name)
        attachment = email.get_payload()[-1]
        if item.content_id:
            attachment['Content-ID'] = '<' + item.content_id.strip('<> ') + '>'
    return email


def outlook_cache(source, stats):
    try:
        from open_ost2pst.reader import pff_reader as reader
        pypff = reader._load_pypff()
    except (ImportError, RuntimeError) as error:
        raise ValueError('OST conversion needs a compatible local libpff Python reader.') from error
    from open_ost2pst.model import Folder, Mailbox

    store = pypff.file()
    store.open(str(source))
    try:
        report = reader.ExtractionReport(path=str(source))
        definitions = reader._extract_nameid_definitions(store, report)
        root = reader._select_logical_root(store.get_root_folder())

        def walk(folder, path):
            if path:
                yield path, None
            for index in range(folder.number_of_sub_messages):
                item = folder.get_sub_message(index)
                message = reader._extract_message(item, report, definitions)
                try:
                    kind = (message.message_class or 'IPM.Note').casefold()
                    if not (kind.startswith('ipm.note') or kind.startswith('report.') or kind.startswith('ipm.schedule.meeting')):
                        stats['skipped'] += 1
                        continue
                    if report.attachments_failed:
                        raise ValueError('An OST attachment could not be recovered.')
                    yield path, pff_to_email(message).as_bytes(policy=policy.SMTP)
                finally:
                    Mailbox(Folder('temporary', messages=[message])).cleanup()
            used = set()
            for index in range(folder.number_of_sub_folders):
                child = folder.get_sub_folder(index)
                base = name = folder_name(child.name)
                suffix = 2
                while name.casefold() in used:
                    name = f'{base} ({suffix})'
                    suffix += 1
                used.add(name.casefold())
                yield from walk(child, path + (name,))

        yield from walk(root, ())
    finally:
        store.close()


def messages_for(source, mode, working, stats):
    if mode == 'zip':
        return zip_eml(source)
    if mode == 'mbox':
        return mbox_mail(source)
    if mode == 'maildir':
        return maildir_mail(source)
    if mode == 'msg':
        return outlook_msg(source)
    if mode == 'olm':
        return outlook_mac(source, working / 'olm-content')
    if mode == 'ost':
        return outlook_cache(source, stats)
    if mode == 'eml-tree':
        return eml_tree(source)
    raise ValueError('Unsupported source format.')


def normalized(records, stats):
    seen = {}
    for folder, raw in records:
        actual = tuple(folder_name(value) for value in folder)
        key = tuple(unicodedata.normalize('NFC', value).casefold() for value in actual)
        old = seen.setdefault(key, folder)
        if old != folder:
            raise ValueError('Two source folders would become the same folder in the output.')
        if raw is not None:
            if len(raw) > MAX_EML:
                raise ValueError('A message exceeds the 128 MiB limit.')
            if not PARSER.parsebytes(raw[:262144], headersonly=True).keys():
                raise ValueError('A source message has no readable email headers.')
            stats['messages'] += 1
        yield actual, raw


@contextmanager
def pst_writer(node, output, name):
    if not node:
        raise ValueError('PST output requires Node.js.')
    environment = {k: v for k, v in os.environ.items() if k not in ('NODE_OPTIONS', 'NODE_PATH')}
    with subprocess.Popen([node, str(ROOT / 'write.mjs'), str(output), name],
                          stdin=subprocess.PIPE, env=environment) as writer:
        def send(record):
            writer.stdin.write(json.dumps(record, ensure_ascii=True).encode('ascii') + b'\n')
        try:
            yield send
            writer.stdin.close()
            if writer.wait() != 0:
                raise RuntimeError('The PST writer could not finish the archive.')
        except BaseException:
            if writer.poll() is None:
                writer.terminate()
            raise


def export_mail(records, target, output, node, name, stats):
    if target == 'pst':
        with pst_writer(node, output, name) as send:
            for folder, raw in records:
                location = '/'.join(folder)
                if raw is None:
                    send({'kind': 'folder', 'folder': location})
                else:
                    send({'kind': 'message', 'folder': location, 'message': parse_message(raw)})
        summary = json.loads((output / 'summary.json').read_text())
        if summary['messages'] != stats['messages']:
            raise RuntimeError('The PST message count did not match the source.')
        stats['undated'] = summary['undated']
        (output / 'summary.json').unlink()
        return 'Mail.pst'

    if target == 'msg':
        from aspose.email_foss.msg import MapiMessage
    mbox_paths = {}
    taken_paths = set()
    for folder, raw in records:
        location = output.joinpath(*folder)
        if target == 'maildir':
            if any(component.casefold() in ('cur', 'new', 'tmp') for component in folder):
                raise ValueError('A source folder uses a reserved Maildir folder name (cur, new, or tmp).')
            for child in ('tmp', 'new', 'cur'):
                (location / child).mkdir(parents=True, exist_ok=True)
            if raw is not None:
                (location / 'new' / f'{stats["messages"]:09d}.mail').write_bytes(raw)
        elif target == 'mbox':
            parent = output.joinpath(*folder[:-1])
            name = folder[-1] if folder else 'Mailbox'
            parent.mkdir(parents=True, exist_ok=True)
            if folder not in mbox_paths:
                path = parent / (name + '.mbox')
                suffix = 2
                while str(path).casefold() in taken_paths:
                    path = parent / f'{name} ({suffix}).mbox'
                    suffix += 1
                mbox_paths[folder] = path
                taken_paths.add(str(path).casefold())
            path = mbox_paths[folder]
            with path.open('ab') as handle:
                if raw is not None:
                    handle.write(b'From MAILER-DAEMON Thu Jan  1 00:00:00 1970\n')
                    content = re.sub(rb'^(>*From )', rb'>\1', raw.replace(b'\r\n', b'\n'), flags=re.MULTILINE)
                    handle.write(content)
                    handle.write(b'\n' if content.endswith(b'\n') else b'\n\n')
        else:
            location.mkdir(parents=True, exist_ok=True)
            if raw is None:
                continue
            item = location / f'{stats["messages"]:09d}.{target}'
            if target == 'eml':
                item.write_bytes(raw)
            elif target == 'msg':
                MapiMessage.from_email_message(PARSER.parsebytes(raw)).save(item)
            else:
                raise ValueError('Unsupported output format.')
    return None


def run(mode, target, source, output, node, name):
    output = Path(output)
    stats = {'messages': 0, 'undated': 0, 'skipped': 0}
    records = normalized(messages_for(Path(source), mode, output.parent, stats), stats)
    artifact = export_mail(records, target, output, node, name, stats)
    if not stats['messages']:
        raise ValueError('The source does not contain readable email messages.')
    stats['file'] = artifact
    (output.parent / 'summary.json').write_text(json.dumps(stats), encoding='utf-8')


if __name__ == '__main__':
    try:
        run(*sys.argv[1:])
    except Exception as error:
        print(f'Conversion failed: {error}', file=sys.stderr)
        sys.exit(1)
