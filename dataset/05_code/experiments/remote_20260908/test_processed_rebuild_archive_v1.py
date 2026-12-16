"""Offline archive integrity, safe restore, idempotence and bounded-memory tests."""
import hashlib
import io
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock
import processed_rebuild_archive_v1 as archive


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'source'; self.source.mkdir()
        self.selected = self.root / 'selection.json'
        self.bundle = self.root / 'bundle'; self.destination = self.root / 'destination'

    def select(self, files):
        rows = []
        for name, value in files.items():
            path = self.source / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(value)
            rows.append({'path': name, 'bytes': len(value), 'sha256': sha(value), 'source_role': 'PROCESSED_DATA'})
        self.selected.write_text(json.dumps({'schema_version': archive.SELECTION_SCHEMA,
            'campaign_id': 'fixture', 'records': rows}))
        return rows

    def pack(self, files=None):
        if files is not None:
            self.select(files)
        return archive.pack(self.source, self.selected, self.bundle, shard_bytes=8192)

    def test_multishard_roundtrip_readonly_preflight_and_idempotence(self):
        files = {'data/clean/a.json': os.urandom(90000), 'derived/stock_v1/panels/202301.npz': os.urandom(30000),
                 'inputs/empty': b'', 'inputs/轴.txt': b'calendar-and-assets'}
        doc = self.pack(files)
        self.assertGreater(len(doc['parts']), 1)
        self.assertTrue(all(p['bytes'] <= 8192 for p in doc['parts']))
        self.assertEqual((self.bundle / 'selection.json').read_bytes(), self.selected.read_bytes())
        self.assertEqual(archive.restore(self.bundle, self.destination, verify=True)['state'], 'VERIFIED')
        self.assertFalse(self.destination.exists())
        self.assertEqual(archive.restore(self.bundle, self.destination)['materialized'], len(files))
        before = {k: (self.destination / k).stat().st_mtime_ns for k in files}
        self.assertEqual(archive.restore(self.bundle, self.destination)['materialized'], 0)
        self.assertEqual(archive.restore(self.bundle, self.destination, verify=True)['existing_identical'], len(files))
        self.assertEqual(before, {k: (self.destination / k).stat().st_mtime_ns for k in files})
        for name, value in files.items():
            self.assertEqual((self.destination / name).read_bytes(), value)

    def test_existing_conflict_prevents_all_writes(self):
        self.pack({'first': b'new', 'nested/last': b'expected'})
        (self.destination / 'nested').mkdir(parents=True)
        (self.destination / 'nested/last').write_bytes(b'original')
        with self.assertRaisesRegex(ValueError, 'DESTINATION_CONFLICT'):
            archive.restore(self.bundle, self.destination)
        self.assertFalse((self.destination / 'first').exists())
        self.assertEqual((self.destination / 'nested/last').read_bytes(), b'original')

    def test_source_integrity_and_component_safety(self):
        for bad in ['../outside', '/absolute', 'a/../../bad', 'a/./b', 'a//b', 'a\\b', '.env', 'inputs/.env.local', 'X:other']:
            with self.subTest(path=bad), self.assertRaises(ValueError):
                archive.safe_path(bad)
        self.select({'a': b'known'})
        (self.source / 'a').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'SOURCE_SHA'):
            self.pack()
        self.assertFalse(self.bundle.exists())
        (self.source / 'a').unlink(); (self.source / 'a').symlink_to(self.selected)
        with self.assertRaises(OSError):
            self.pack()
        (self.source / 'a').unlink(); os.mkfifo(self.source / 'a')
        with self.assertRaisesRegex(ValueError, 'REGULAR_FILE_REQUIRED'):
            self.pack()
        (self.source / 'a').unlink()
        outside = self.root / 'outside'; outside.mkdir(); (outside / 'a').write_bytes(b'known')
        (self.source / 'nested').symlink_to(outside, target_is_directory=True)
        with self.assertRaises(OSError):
            archive.regular_file(self.source, 'nested/a')

    def test_destination_symlink_is_rejected(self):
        self.pack({'nested/a': b'known'})
        outside = self.root / 'outside'; outside.mkdir(); self.destination.mkdir()
        (self.destination / 'nested').symlink_to(outside, target_is_directory=True)
        with self.assertRaises(OSError):
            archive.restore(self.bundle, self.destination)
        self.assertFalse((outside / 'a').exists())

    def test_shard_selection_and_package_integrity(self):
        doc = self.pack({'a': os.urandom(32000)})
        p = self.bundle / doc['parts'][0]['path']; raw = p.read_bytes()
        p.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
        with self.assertRaisesRegex(ValueError, 'PART_SHA'):
            archive.restore(self.bundle, self.destination)
        self.assertFalse(self.destination.exists()); p.write_bytes(raw)
        manifest_path = self.bundle / 'manifest.json'
        doc['archive_sha256'] = '0' * 64; manifest_path.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError, 'ARCHIVE_SHA'):
            archive.restore(self.bundle, self.destination)
        doc['archive_sha256'] = sha(b''.join((self.bundle / x['path']).read_bytes() for x in doc['parts']))
        manifest_path.write_text(json.dumps(doc))
        (self.bundle / 'selection.json').write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError, 'SELECTION_BINDING'):
            archive.restore(self.bundle, self.destination)

    def forged(self, members, suffix=b''):
        rows = [{'path': 'a', 'bytes': 2, 'sha256': sha(b'ok')}]
        raw = json.dumps({'schema_version': archive.SELECTION_SCHEMA, 'campaign_id': 'fixture', 'records': rows}).encode()
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode='w', format=tarfile.PAX_FORMAT) as tar:
            for name, kind, data in members:
                info = tarfile.TarInfo(name); info.type = kind
                if kind == tarfile.REGTYPE:
                    info.size = len(data); tar.addfile(info, io.BytesIO(data))
                else:
                    info.linkname = '../outside'; tar.addfile(info)
        import gzip
        compressed = gzip.compress(buffer.getvalue() + suffix, mtime=0)
        self.bundle.mkdir(exist_ok=True)
        (self.bundle / 'selection.json').write_bytes(raw)
        part = 'part_00000.tar.gz.part'; (self.bundle / part).write_bytes(compressed)
        doc = {'schema_version': archive.ARCHIVE_SCHEMA, 'format': 'tar+gzip', 'campaign_id': 'fixture',
            'selection_path': 'selection.json', 'selection_bytes': len(raw), 'selection_sha256': sha(raw),
            'file_count': 1, 'uncompressed_file_bytes': 2, 'archive_bytes': len(compressed),
            'archive_sha256': sha(compressed), 'shard_bytes_max': archive.MAX_SHARD,
            'parts': [{'path': part, 'bytes': len(compressed), 'sha256': sha(compressed)}]}
        (self.bundle / 'manifest.json').write_text(json.dumps(doc))

    def test_forged_tar_members_are_refused_before_writes(self):
        cases = [[('../outside', tarfile.REGTYPE, b'ok')], [('a', tarfile.SYMTYPE, b'')],
                 [('a', tarfile.LNKTYPE, b'')], [('a', tarfile.FIFOTYPE, b'')],
                 [('a', tarfile.DIRTYPE, b'')], [('a', tarfile.REGTYPE, b'ok')] * 2,
                 [('extra', tarfile.REGTYPE, b'ok')], [('a', tarfile.REGTYPE, b'NO')], []]
        for members in cases:
            with self.subTest(members=members):
                self.forged(members)
                with self.assertRaises(ValueError):
                    archive.restore(self.bundle, self.destination)
                self.assertFalse(self.destination.exists())
        self.forged([('a', tarfile.REGTYPE, b'ok')], suffix=b'forged-trailing-member')
        with self.assertRaisesRegex(ValueError, 'TRAILING_ARCHIVE_DATA'):
            archive.restore(self.bundle, self.destination)
        self.assertFalse(self.destination.exists())

    def test_duplicate_selection_and_json_keys_are_refused(self):
        rows = self.select({'a': b'ok'})
        doc = json.loads(self.selected.read_text()); doc['records'] += rows
        with self.assertRaisesRegex(ValueError, 'DUPLICATE_SELECTION_PATH'):
            archive.selection_records(json.dumps(doc).encode())
        with self.assertRaisesRegex(ValueError, 'DUPLICATE_JSON_KEY'):
            archive.selection_records(b'{"records":[],"records":[]}')
        doc['records'] = rows + [{**rows[0], 'path': 'a/child'}]
        with self.assertRaisesRegex(ValueError, 'FILE_DIRECTORY_COLLISION'):
            archive.selection_records(json.dumps(doc).encode())

    def test_256_mib_input_under_192_mib_address_limit(self):
        # A full input read would exceed the child address-space limit.
        large = self.source / 'panel.bin'; h = hashlib.sha256(); block = b'processed-axis\0' * 65536
        remaining = 256 * 1024 * 1024
        with large.open('wb') as f:
            while remaining:
                chunk = block[:min(len(block), remaining)]; f.write(chunk); h.update(chunk); remaining -= len(chunk)
        self.selected.write_text(json.dumps({'schema_version': archive.SELECTION_SCHEMA, 'campaign_id': 'memory',
            'records': [{'path': 'panel.bin', 'bytes': large.stat().st_size, 'sha256': h.hexdigest()}]}))
        script = """import resource,sys,json
import processed_rebuild_archive_v1 as m
resource.setrlimit(resource.RLIMIT_AS,(192*1024*1024,192*1024*1024))
m.pack(sys.argv[1],sys.argv[2],sys.argv[3])
r=m.restore(sys.argv[3],sys.argv[4])
print(json.dumps({'files':r['file_count'],'rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}))
"""
        result = subprocess.run([sys.executable, '-B', '-c', script, str(self.source), str(self.selected),
            str(self.bundle), str(self.destination)], cwd=Path(__file__).parent, capture_output=True, text=True, timeout=90)
        self.assertEqual(result.returncode, 0, result.stderr)
        outcome = json.loads(result.stdout); self.assertEqual(outcome['files'], 1)
        self.assertLess(outcome['rss_kib'], 512 * 1024)


if __name__ == '__main__':
    unittest.main()
