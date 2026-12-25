import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'Mailbox Converter Backend'))
from detect import detect, detect_all
from batch import convert_batch

RAW = b'From: test@example.invalid\nSubject: Synthetic\n\nBody\n'
BOX = b'From sender@example.invalid Fri Dec 25 12:00:00 2026\n' + RAW


class Detection(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / 'out'
        self.out.mkdir()
        self.zip = self.root / 'mail.zip'

    def pack(self, entries):
        with ZipFile(self.zip, 'w') as archive:
            for name, raw in entries.items():
                archive.writestr(name, raw)
        return self.zip

    def test_apple_mail_zips_for_preview_and_conversion(self):
        import preview
        from zipfile import ZIP_DEFLATED
        for layout, prefix in enumerate(('Export/Inbox.mbox/', 'Inbox.mbox/', '')):
            with self.subTest(layout=layout):
                with ZipFile(self.zip, 'w', ZIP_DEFLATED) as archive:
                    if prefix:
                        archive.writestr(prefix, b'')
                        archive.writestr(prefix + 'table_of_contents', b'index')
                    archive.writestr('__MACOSX/' + prefix + '._mbox', b'metadata')
                    archive.writestr(prefix + 'mbox', BOX * 2)
                self.assertEqual(detect(self.zip), 'mbox')
                for packaging in ('folder', 'single'):
                    dest = self.out / f'{layout}-{packaging}'
                    dest.mkdir()
                    result = convert_batch([self.zip], 'mbox', 'eml', dest, packaging=packaging)
                    self.assertEqual(result['messages'], 2)
                    if packaging == 'folder':
                        entries = preview.index(dest)['entries']
                        self.assertEqual(len(entries), 2)
                        self.assertEqual(preview.detail(dest, entries[0]['id'])['body'], 'Body')
                    else:
                        with ZipFile(dest / 'Mail.zip') as converted:
                            self.assertEqual(len(preview.index(converted)['entries']), 2)

    def test_multiple_boxes_and_folder_identity(self):
        self.pack({'Account A/Inbox.mbox': BOX, 'Account B/Inbox.mbox': BOX})
        self.assertEqual(detect(self.zip), 'mbox')
        summary = convert_batch([self.zip], 'mbox', 'eml', self.out, packaging='folder')
        self.assertEqual(summary['messages'], 2)
        self.assertEqual({p.parent.parent.name for p in self.out.rglob('*.eml')}, {'Account A', 'Account B'})

    def test_enclosing_apple_mail_folder(self):
        root = self.root / 'Account'
        for name in ('Inbox.mbox', 'Sent.mbox'):
            package = root / name
            package.mkdir(parents=True)
            (package / 'mbox').write_bytes(BOX)
            (package / 'table_of_contents').write_bytes(b'index')
        self.assertEqual(detect(root), 'mbox')
        summary = convert_batch([root], 'mbox', 'eml', self.out, packaging='folder')
        self.assertEqual(summary['messages'], 2)
        self.assertEqual({p.parent.name for p in self.out.rglob('*.eml')}, {'Inbox.mbox', 'Sent.mbox'})

    def test_mixed_unknown_and_unsafe(self):
        for entries in ({'a.eml': RAW, 'b.mbox': BOX}, {'nothing.txt': RAW},
                        {'../escape.eml': RAW}, {'bad.eml': b'garbage'},
                        {'inner.zip': b'PK', 'good.eml': RAW}):
            with self.subTest(files=list(entries)), self.assertRaises(ValueError):
                detect(self.pack(entries))
        self.pack({'a.eml': RAW, 'b.mbox': BOX})
        with self.assertRaisesRegex(ValueError, 'Mixed'):
            convert_batch([self.zip], 'zip', 'pst', self.out)
        self.assertFalse(list(self.out.iterdir()))

    def test_loose_eml_and_zip(self):
        loose = self.root / 'test.EML'
        loose.write_bytes(RAW)
        self.pack({'Nested/other.eml': RAW})
        self.assertEqual(detect_all([loose, self.zip]), 'zip')
        self.assertEqual(convert_batch([loose, self.zip], 'zip', 'maildir', self.out)['messages'], 2)
        loose.write_bytes(BOX)
        with self.assertRaisesRegex(ValueError, 'Mixed'):
            detect_all([loose, self.zip])

    def test_maildir_and_olm_structure(self):
        self.pack({'Account/cur/item:2,S': RAW, 'Account/new/other': RAW})
        self.assertEqual(detect(self.zip), 'maildir')
        self.assertEqual(convert_batch([self.zip], 'maildir', 'eml', self.out)['messages'], 2)
        self.assertEqual(detect(self.pack({'Accounts/A/com.microsoft.__Messages/message_1.xml': b'<test/>'})), 'olm')

    @unittest.skipUnless(shutil.which('node') and shutil.which('readpst'), 'Requires Node and readpst')
    def test_two_real_psts_in_zip(self):
        self.pack({'Inbox/a.eml': RAW})
        work = self.root / 'pst'
        work.mkdir()
        convert_batch([self.zip], 'zip', 'pst', work, node=shutil.which('node'))
        pst = (work / 'Mail.pst').read_bytes()
        self.pack({'A.pst': pst, 'B.pst': pst})
        self.assertEqual(detect(self.zip), 'pst')
        summary = convert_batch([self.zip], 'pst', 'eml', self.out, engine=shutil.which('readpst'))
        self.assertEqual(summary['messages'], 2)
        with ZipFile(self.out / 'Mail.zip') as archive:
            self.assertEqual({n.split('/')[0] for n in archive.namelist() if n.endswith('.eml')}, {'A.pst', 'B.pst'})
