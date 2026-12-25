from pathlib import Path
import random
import shutil
import sys
import tempfile
import unittest
from email.message import EmailMessage
from email.parser import BytesParser
from email import policy
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'Mailbox Converter Backend'))
from batch import convert_batch


class Batch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.output = self.root / 'out'
        self.output.mkdir()
        self.expected = {}
        self.sources = []
        for i in range(2):
            parent = self.root / str(i)
            parent.mkdir()
            source = parent / 'Mail.zip'
            self.sources.append(source)
            with ZipFile(source, 'w') as archive:
                archive.writestr('Empty/', b'')
                for j in range(3):
                    name = f'{i}-{j}'
                    msg = EmailMessage()
                    msg['Subject'] = 'Synthetïc ' + name
                    msg['From'] = 'sender@example.invalid'
                    msg['To'] = 'recipient@example.invalid'
                    msg['Date'] = 'Fri, 25 Dec 2026 10:00:00 +0000'
                    msg.set_content('Testing message ' + name)
                    payload = random.Random(i * 3 + j).randbytes(1800)
                    msg.add_attachment(payload, maintype='application', subtype='octet-stream', filename='test.bin')
                    raw = msg.as_bytes()
                    self.expected[name] = (raw, payload)
                    archive.writestr(f'Inbox/{j}.eml', raw)
        self.originals = [x.read_bytes() for x in self.sources]

    def test_batch_single_and_split_eml(self):
        # EML ZIP -> EML is intentionally disabled as a same-format conversion.
        # Build two MBOX sources with the real format exporter, then convert to EML.
        from formats import run
        raw_sources, self.sources = self.sources, []
        for index, archive in enumerate(raw_sources):
            area = self.root / ('mbox-' + str(index))
            area.mkdir()
            run('zip', 'mbox', str(archive), str(area), '', 'Synthetic')
            mbox = area / 'Inbox.mbox'
            # MBOX normalizes line endings/escaping; source message inventory remains exact.
            name = area / 'Mail.mbox'
            mbox.rename(name)
            self.sources.append(name)
        self.originals = [x.read_bytes() for x in self.sources]
        for packing, cap in [('single', 0), ('split', 4000)]:
            summary = convert_batch(self.sources, 'mbox', 'eml', self.output, packaging=packing, limit=cap)
            self.assertEqual(summary['messages'], 6)
            if packing == 'single':
                self.assertEqual(summary['parts'], 1)
            else:
                self.assertGreater(summary['parts'], 1)
            # MBOX adds message newlines, so verify decoded message fields and attachment bytes.
            found = set()
            for file in self.output.glob('*.zip'):
                if cap:
                    self.assertLessEqual(file.stat().st_size, cap)
                with ZipFile(file) as z:
                    self.assertIsNone(z.testzip())
                    for member in z.namelist():
                        if member.endswith('.eml'):
                            msg = BytesParser(policy=policy.default).parsebytes(z.read(member))
                            key = str(msg['Subject']).split()[-1]
                            self.assertNotIn(key, found)
                            found.add(key)
                            self.assertEqual(next(msg.iter_attachments()).get_payload(decode=True), self.expected[key][1])
                            self.assertTrue(member.startswith('Mail/' if key.startswith('0') else 'Mail (2)/'))
                file.unlink()
            self.assertEqual(found, set(self.expected))
        self.assertEqual([x.read_bytes() for x in self.sources], self.originals)

    def test_split_maildir_zip_preserves_raw(self):
        summary = convert_batch(self.sources, 'zip', 'maildir', self.output, packaging='split', limit=8000)
        self.assertEqual(summary['messages'], 6)
        self.assertGreater(summary['parts'], 1)
        found = {}
        for file in self.output.glob('*.zip'):
            self.assertLessEqual(file.stat().st_size, 8000)
            with ZipFile(file) as z:
                self.assertIsNone(z.testzip())
                for member in z.namelist():
                    if member.endswith('.mail'):
                        raw = z.read(member)
                        key = str(BytesParser(policy=policy.default).parsebytes(raw)['Subject']).split()[-1]
                        self.assertNotIn(key, found)
                        found[key] = raw
        self.assertEqual(found, {k: v[0] for k, v in self.expected.items()})

    def test_invalid_inputs_and_oversized_message(self):
        other = self.root / 'different.msg'
        other.write_bytes(b'not mail')
        for sources in ([self.sources[0], other], [self.sources[0], self.sources[0]]):
            with self.assertRaises(ValueError):
                convert_batch(sources, 'zip', 'maildir', self.output)
        with self.assertRaisesRegex(ValueError, 'exceed'):
            convert_batch(self.sources, 'zip', 'maildir', self.output, packaging='split', limit=100)
        self.assertFalse(list(self.output.iterdir()))
        self.assertEqual([x.read_bytes() for x in self.sources], self.originals)

    def test_windows_olm_unsafe_paths(self):
        from formats import safe_parts
        for member in ('C:/escape.xml', 'Accounts/CON.xml', 'Accounts/file:stream', 'Accounts/trailing.', '../outside'):
            with self.subTest(member=member), self.assertRaises(ValueError):
                safe_parts(member)
        self.assertEqual(safe_parts('Accounts/Inbox/message_1.xml'), ('Accounts', 'Inbox', 'message_1.xml'))

    @unittest.skipUnless(shutil.which('node') and shutil.which('readpst'), 'Requires Node and readpst')
    def test_real_pst_split_roundtrip(self):
        summary = convert_batch(self.sources, 'zip', 'pst', self.output, node=shutil.which('node'),
                                packaging='split', limit=300_000)
        self.assertEqual(summary['messages'], 6)
        pst_files = sorted(self.output.glob('*.pst'))
        self.assertTrue(pst_files)
        self.assertTrue(all(f.stat().st_size <= 300_000 for f in pst_files))
        exported = self.root / 'exported'
        exported.mkdir()
        result = convert_batch(pst_files, 'pst', 'eml', exported, engine=shutil.which('readpst'))
        self.assertEqual(result['messages'], 6)
        found = set()
        with ZipFile(exported / 'Mail.zip') as archive:
            for item in archive.namelist():
                if item.endswith('.eml'):
                    msg = BytesParser(policy=policy.default).parsebytes(archive.read(item))
                    key = str(msg['Subject']).split()[-1]
                    self.assertNotIn(key, found)
                    found.add(key)
                    self.assertEqual(next(msg.iter_attachments()).get_payload(decode=True), self.expected[key][1])
        self.assertEqual(found, set(self.expected))
