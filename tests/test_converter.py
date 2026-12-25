import importlib.util
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


server = load(ROOT / 'Mailbox converter Server/server.py')
helper = load(ROOT / 'Mailbox Converter Backend/convert.py')
preview = load(ROOT / 'Mailbox Converter Backend/preview.py')


def tearDownModule():
    shutil.rmtree(server.TEMP)


class Conversion(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        home = patch.object(Path, 'home', return_value=self.home)
        home.start()
        self.addCleanup(home.stop)
        self.source = self.home / 'copy.pst'
        self.source.write_bytes(b'synthetic')
        server.JOBS['test'] = {}
        self.job = server.JOBS['test']
        self.dest = self.home / 'Downloads/export eml'

    def test_product_name_and_launcher_path(self):
        html = (server.BASE / 'index.html').read_text()
        self.assertIn('<title>Mailbox Converter</title>', html)
        self.assertIn('Mailbox Converter</header>', html)
        self.assertTrue((server.BASE / 'Open Mailbox Converter.command').is_file())
        self.assertEqual(server.BASE.name, 'Mailbox converter Server')

    def test_existing_export(self):
        existing = self.dest / 'Mail'
        existing.mkdir(parents=True)
        marker = existing / 'keep'
        marker.write_text('safe')

        def run(args, **kwargs):
            folder = Path(args[args.index('-o') + 1]) / 'Nested'
            folder.mkdir()
            (folder / '1.EML').touch()
            (folder / 'other.txt').touch()
            return subprocess.CompletedProcess(args, 0, '')

        with patch.object(server, 'READPST', 'readpst'), patch.object(subprocess, 'run', run):
            server.convert('test', self.source, '../Mail.PST')
        self.assertEqual(self.job, dict(status='done', count=1, folder=str(self.dest / 'Mail (2)')))
        self.assertEqual(marker.read_text(), 'safe')
        self.assertFalse(self.source.exists())

    def test_failure_and_empty(self):
        for code in (1, 0):
            with patch.object(server, 'READPST', 'readpst'), patch.object(
                    subprocess, 'run', return_value=subprocess.CompletedProcess([], code, '')):
                self.source.touch()
                server.convert('test', self.source, 'Mail.pst')
            self.assertEqual(self.job['status'], 'error')
            self.assertFalse((self.dest / 'Mail').exists())
            self.assertFalse(self.source.exists())

    def test_missing_tool(self):
        with patch.object(server, 'READPST', None):
            server.convert('test', self.source, 'Mail.pst')
        self.assertEqual(self.job['status'], 'error')
        self.assertFalse(self.source.exists())

    def test_invalid_inventory(self):
        for names in [['../bad.eml'], ['A/a.eml', 'a/b.eml'], ['empty.txt']]:
            with zipfile.ZipFile(self.home / 'mail.zip', 'w') as archive:
                for name in names:
                    archive.writestr(name, 'synthetic')
                with self.assertRaises(ValueError):
                    helper.inventory(archive)

    def test_archive_preview_and_export(self):
        import json
        archive = self.home / 'input.zip'
        raw = b'Subject: Synthetic preview\r\nFrom: sender@example.invalid\r\n\r\nExample body'
        with zipfile.ZipFile(archive, 'w') as z:
            z.writestr('Inbox/example.eml', raw)
        with zipfile.ZipFile(archive) as z:
            entry, = preview.index(z)['entries']
            self.assertEqual(entry['folder'], 'Inbox')
            row, = preview.headers(z, [entry['id']])
            self.assertEqual(row['subject'], 'Synthetic preview')
        output = self.home / 'result'
        output.mkdir()
        subprocess.run([sys.executable, '-I', '-B', str(ROOT / 'Mailbox Converter Backend/formats.py'),
                        'zip', 'eml', str(archive), str(output), '', 'Synthetic'],
                       check=True, capture_output=True)
        self.assertEqual(json.loads((self.home / 'summary.json').read_text())['messages'], 1)
        exported, = output.rglob('*.eml')
        self.assertIn(b'Example body', exported.read_bytes())

    def test_roundtrip(self):
        from email.message import EmailMessage
        from email.parser import BytesParser
        from email import policy
        msg = EmailMessage()
        msg['Subject'] = 'Helsinki test'
        msg['From'] = 'sender@example.invalid'
        msg['To'] = 'recipient@example.invalid'
        msg['Date'] = 'Fri, 25 Dec 2026 10:00:00 +0000'
        msg.set_content('Synthetic body')
        msg.add_attachment(b'abc123', maintype='application', subtype='octet-stream', filename='data.bin')
        archive = self.home / 'input.zip'
        with zipfile.ZipFile(archive, 'w') as z:
            z.writestr('Inbox/example.eml', msg.as_bytes())
        helper.convert(archive, str(self.home), 'node', 'Example')
        original = self.home / 'Mail.pst'
        shutil.copyfile(original, self.source)
        server.convert('test', self.source, 'Mail.pst')
        self.assertEqual(self.job['status'], 'done', self.job)
        self.assertEqual(self.job['count'], 1)
        self.assertTrue(original.exists())
        path, = self.dest.rglob('*.eml')
        mail = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
        self.assertEqual(mail['Subject'], msg['Subject'])
        self.assertIn('Synthetic body', mail.get_body().get_content())
        item, = mail.iter_attachments()
        self.assertEqual(item.get_payload(decode=True), b'abc123')
