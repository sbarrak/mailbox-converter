"""Offline batch conversion. Only publish a complete, verified result."""
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED, is_zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from formats import export_mail, messages_for, normalized, folder_name, raw_file, MAX_EML
from detect import detect, members, folder_mailboxes

MODES = {'pst', 'zip', 'mbox', 'msg', 'olm', 'ost', 'maildir'}
TARGETS = {'pst', 'eml', 'mbox', 'msg', 'maildir'}


def safe_component(name):
    if (not name or name in ('.', '..') or name.endswith(('.', ' '))
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
            or re.fullmatch(r'(?i)(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])', name.split('.')[0])):
        raise ValueError('A source folder name cannot be represented safely on both platforms.')
    return name


def snapshot(source, target):
    state = source.lstat()
    if stat.S_ISLNK(state.st_mode) or getattr(state, 'st_file_attributes', 0) & 0x400:
        raise ValueError('Archives cannot include symbolic links or junctions.')
    if stat.S_ISDIR(state.st_mode):
        target.mkdir()
        for child in source.iterdir():
            snapshot(child, target / child.name)
    elif stat.S_ISREG(state.st_mode):
        shutil.copyfile(source, target)
    else:
        raise ValueError('Select regular files or archive folders.')


def check_source(path, mode):
    if detect(path) != mode:
        raise ValueError('All selected inputs must have the same source format.')


def read_source(path, mode, area, engine, stats):
    if mode == 'pst':
        return pst_records(path, area, engine, stats)
    if mode == 'zip' and not is_zipfile(path):
        return [((), raw_file(path))]
    return messages_for(path, mode, area, stats)


def container_records(path, mode, area, engine, stats):
    check_source(path, mode)
    if path.is_dir() and mode == 'mbox' and not (path / 'mbox').is_file():
        for item in folder_mailboxes(path):
            relative = item.relative_to(path)
            prefix = relative.parts[:-1] if item.name == 'mbox' else relative.parts
            found = False
            for folder, raw in read_source(item, mode, area, engine, stats):
                found |= raw is not None
                yield prefix + folder, raw
            if not found:
                raise ValueError('A mailbox contains no readable mail.')
        return
    if path.is_dir() or not is_zipfile(path):
        yield from read_source(path, mode, area, engine, stats)
        return
    with ZipFile(path) as archive:
        kind, entries = members(archive)
        if kind in ('zip', 'olm-tree'):
            yield from read_source(path, mode, area, engine, stats)
            return
        for index, (parts, info) in enumerate(entries):
            if kind == 'maildir':
                if info.file_size > MAX_EML:
                    raise ValueError('Maildir message exceeds 128 MiB.')
                yield parts[:-2], archive.read(info)
                continue
            with tempfile.TemporaryDirectory(dir=area) as tmp:
                folder = Path(tmp)
                item = folder / ('input.' + kind)
                with archive.open(info) as src, item.open('xb') as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
                check_source(item, mode)
                prefix = parts[:-1] if kind == 'msg' else parts
                found = False
                for nested, raw in read_source(item, mode, folder, engine, stats):
                    found |= raw is not None
                    yield prefix + nested, raw
                if not found:
                    raise ValueError(f'Mailbox {index + 1} contains no readable mail.')


def pst_records(path, working, engine, stats):
    if not engine:
        raise ValueError('PST import needs readpst installed locally.')
    extracted = working / 'extracted'
    extracted.mkdir()
    result = subprocess.run([engine, '-e', '-8', '-t', 'e', '-o', str(extracted), str(path)],
                            cwd=working, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    log = result.stdout.decode('utf-8', errors='replace')
    if result.returncode or re.search(r'permission denied|could not open (?:file|output)|cannot open (?:file|output)|no space left on device', log, re.I):
        raise ValueError('PST extraction failed; no batch output was saved.')
    stats['skipped'] += sum(int(n) for n in re.findall(r'(\d+) items skipped', log))
    return messages_for(extracted, 'eml-tree', working, stats)


def zip_tree(tree, output):
    with ZipFile(output, 'x', compression=ZIP_DEFLATED, allowZip64=True) as archive:
        for path in sorted(tree.rglob('*')):
            archive.write(path, path.relative_to(tree).as_posix())
    with ZipFile(output) as archive:
        if archive.testzip() is not None:
            raise ValueError('ZIP integrity check failed.')


def verify_pst(path):
    with path.open('rb') as file:
        header = file.read(192)
    if len(header) != 192 or header[:4] != b'!BDN' or int.from_bytes(header[184:192], 'little') != path.stat().st_size:
        raise ValueError('PST output failed its size/header check.')


def convert_batch(sources, mode, target, output, node='', engine='', packaging='single', limit=0, progress=lambda _: None):
    """Output must be a fresh empty job-owned directory; caller handles publication."""
    output = Path(output)
    if mode not in MODES or target not in TARGETS or {'zip': 'eml'}.get(mode, mode) == target:
        raise ValueError('Choose different supported input and output formats.')
    if packaging not in ('folder', 'single', 'split') or packaging == 'folder' and target == 'pst':
        raise ValueError('Invalid output packaging.')
    if packaging == 'split' and (not isinstance(limit, int) or limit <= 0):
        raise ValueError('Enter a positive maximum file size.')
    paths = [Path(p).absolute() for p in sources]
    if not paths or len({os.path.normcase(str(p.resolve())) for p in paths}) != len(paths):
        raise ValueError('Select one or more distinct archives.')
    for path in paths:
        check_source(path, mode)
    if any(p.resolve() in output.resolve().parents or p.resolve() == output.resolve() for p in paths):
        raise ValueError('Output cannot be inside a source archive.')
    if not output.is_dir() or output.is_symlink() or any(output.iterdir()):
        raise ValueError('Output must be a fresh empty directory.')
    totals = {'messages': 0, 'skipped': 0, 'undated': 0, 'file': None, 'parts': 0}
    with tempfile.TemporaryDirectory(prefix='mail-batch-') as tmp:
        work = Path(tmp)
        if any(p.resolve() in work.resolve().parents or p.resolve() == work.resolve() for p in paths):
            raise ValueError('A source archive cannot contain the job workspace.')
        spool = work / 'records'
        spool.mkdir()
        items = []
        folders = []
        used = set()
        for index, source in enumerate(paths, 1):
            progress(f'Reading archive {index} of {len(paths)}…')
            name = safe_component(folder_name(source.stem))
            prefix = name
            suffix = 2
            while prefix.casefold() in used:
                prefix = f'{name} ({suffix})'
                suffix += 1
            used.add(prefix.casefold())
            area = work / f'source-{index}'
            area.mkdir()
            copy = area / ('input' + source.suffix)
            snapshot(source, copy)
            stats = {'messages': 0, 'skipped': 0, 'undated': 0}
            records = container_records(copy, mode, area, engine, stats)
            for folder, raw in normalized(records, stats):
                location = ((prefix,) if len(paths) > 1 else ()) + tuple(map(safe_component, folder))
                if raw is None:
                    folders.append(location)
                else:
                    file = spool / str(len(items))
                    file.write_bytes(raw)
                    items.append((location, file, len(raw)))
            if not stats['messages']:
                raise ValueError(f'Archive {index} contains no readable email messages.')
            totals['messages'] += stats['messages']
            totals['skipped'] += stats['skipped']
            shutil.rmtree(area)

        def render(group, directory):
            stats = {'messages': 0, 'skipped': 0, 'undated': 0}
            def records():
                for folder in dict.fromkeys(folders):
                    yield folder, None
                for folder, file, _ in group:
                    stats['messages'] += 1
                    yield folder, file.read_bytes()
            artifact = export_mail(records(), target, directory, node, 'Mailbox', stats)
            if stats['messages'] != len(group):
                raise ValueError('The output count does not match the input inventory.')
            if artifact:
                verify_pst(directory / artifact)
            return artifact, stats

        def part(group):
            progress(f'Creating output part {totals["parts"] + 1}…')
            with tempfile.TemporaryDirectory(dir=work) as part_dir:
                trial = Path(part_dir)
                tree = trial / 'mail'
                tree.mkdir()
                artifact, stats = render(group, tree)
                if artifact:
                    file = tree / artifact
                    ext = 'pst'
                else:
                    file = trial / 'archive.zip'
                    zip_tree(tree, file)
                    ext = 'zip'
                if packaging == 'split' and file.stat().st_size > limit:
                    if len(group) == 1:
                        raise ValueError('One message and its archive overhead exceed the maximum size. Increase the limit.')
                    middle = len(group) // 2
                    part(group[:middle])
                    part(group[middle:])
                    return
                totals['parts'] += 1
                totals['undated'] += stats['undated']
                filename = f'Mail-{totals["parts"]:03d}.{ext}' if packaging == 'split' else f'Mail.{ext}'
                shutil.move(str(file), output / filename)
                if packaging == 'split' and (output / filename).stat().st_size > limit:
                    raise ValueError('Final output exceeds the requested maximum size.')
                if packaging == 'single':
                    totals['file'] = filename

        if packaging == 'folder':
            _, stats = render(items, output)
            totals['parts'] = 1
            totals['undated'] = stats['undated']
        elif packaging == 'single':
            part(items)
        else:
            # Greedy raw-byte groups avoid repeated large archive builds. Final sizes
            # (including headers and ZIP metadata) are measured, never estimated.
            group, size = [], 0
            for item in items:
                if group and size + item[2] > limit:
                    part(group)
                    group, size = [], 0
                group.append(item)
                size += item[2]
            if group:
                part(group)
    return totals


def main(manifest):
    config = json.loads(Path(manifest).read_text(encoding='utf-8'))
    summary = Path(config.pop('summary'))
    result = convert_batch(**config, progress=lambda msg: print(msg, flush=True))
    summary.write_text(json.dumps(result), encoding='utf-8')


if __name__ == '__main__':
    try:
        main(sys.argv[1])
    except Exception as error:
        print(f'Conversion failed: {error}', file=sys.stderr)
        sys.exit(1)
