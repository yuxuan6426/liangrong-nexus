"""Stream a frozen processed-data selection into verified <=8 MiB archive shards.

pack --campaign-root R --selection S --output NEW_ARCHIVE_DIRECTORY
restore --archive A --destination D [--verify]

Selection schema: qf.processed-rebuild-selection.v1, campaign_id, and records
with POSIX relative path, bytes, sha256. Other selection provenance is preserved.
--verify performs the entire restore preflight without creating destination files.
All archive members are checked before any restore writes. Existing identical
files are reused; conflicting bytes stop the preflight. No network operations.
"""
from __future__ import annotations
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tarfile
import uuid

CHUNK = 1024 * 1024
MAX_SHARD = 8 * CHUNK
SELECTION_SCHEMA = 'qf.processed-rebuild-selection.v1'
ARCHIVE_SCHEMA = 'qf.processed-rebuild-archive.v1'
HEX = re.compile(r'[0-9a-f]{64}')


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def safe_path(value):
    require(isinstance(value, str) and value and not value.startswith('/'), 'RELATIVE_PATH_REQUIRED')
    require('\\' not in value and ':' not in value and all(ord(c) >= 32 for c in value), 'UNSAFE_PATH')
    parts = value.split('/')
    require(all(p not in ('', '.', '..') and not p.lower().startswith('.env') for p in parts), 'UNSAFE_PATH')
    return parts


def hash_stream(stream):
    h = hashlib.sha256(); size = 0
    for chunk in iter(lambda: stream.read(CHUNK), b''):
        h.update(chunk); size += len(chunk)
    return size, h.hexdigest()


def directory_fd(root, parts=(), create=False):
    # Open each directory separately: no symlink component is followed.
    absolute = Path(os.path.abspath(root))
    fd = os.open(absolute.anchor, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in [*absolute.parts[1:], *parts]:
            if create:
                try:
                    os.mkdir(part, 0o755, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd); fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def regular_file(root, relative):
    parts = safe_path(relative)
    parent = directory_fd(root, parts[:-1])
    try:
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    finally:
        os.close(parent)
    try:
        require(stat.S_ISREG(os.fstat(fd).st_mode), 'REGULAR_FILE_REQUIRED:' + relative)
        return os.fdopen(fd, 'rb')
    except BaseException:
        os.close(fd)
        raise


def small_bytes(root, relative, limit=64 * CHUNK):
    with regular_file(root, relative) as f:
        require(os.fstat(f.fileno()).st_size <= limit, 'METADATA_SIZE_LIMIT')
        return f.read()


def unique_json(raw):
    def pairs(items):
        result = {}
        for k, v in items:
            require(k not in result, 'DUPLICATE_JSON_KEY')
            result[k] = v
        return result
    return json.loads(raw, object_pairs_hook=pairs)


def selection_records(raw):
    doc = unique_json(raw)
    require(doc.get('schema_version') == SELECTION_SCHEMA, 'SELECTION_SCHEMA')
    require(isinstance(doc.get('campaign_id'), str) and doc['campaign_id'], 'CAMPAIGN_ID')
    rows = doc.get('records')
    require(isinstance(rows, list) and rows, 'EMPTY_SELECTION')
    names = set()
    for row in rows:
        require(isinstance(row, dict), 'RECORD_SCHEMA')
        parts = safe_path(row.get('path'))
        require(row['path'] not in names, 'DUPLICATE_SELECTION_PATH')
        names.add(row['path'])
        require(type(row.get('bytes')) is int and row['bytes'] >= 0, 'RECORD_BYTES')
        require(isinstance(row.get('sha256'), str) and HEX.fullmatch(row['sha256']), 'RECORD_SHA')
    for name in names:
        parts = name.split('/')
        require(not any('/'.join(parts[:i]) in names for i in range(1, len(parts))), 'FILE_DIRECTORY_COLLISION')
    return doc, rows


class ShardWriter:
    def __init__(self, root, cap):
        self.root, self.cap = Path(root), cap
        self.parts = []; self.file = None; self.total = 0; self.total_hash = hashlib.sha256()

    def write(self, data):
        view = memoryview(data); original = len(view)
        while view:
            if self.file is None:
                self.name = f'part_{len(self.parts):05d}.tar.gz.part'
                self.file = (self.root / self.name).open('xb')
                self.part_size = 0; self.part_hash = hashlib.sha256()
            n = min(len(view), self.cap - self.part_size)
            block = view[:n]; self.file.write(block)
            self.part_hash.update(block); self.total_hash.update(block)
            self.part_size += n; self.total += n; view = view[n:]
            if self.part_size == self.cap:
                self.finish_part()
        return original

    def finish_part(self):
        if self.file is not None:
            self.file.flush(); os.fsync(self.file.fileno()); self.file.close(); self.file = None
            self.parts.append({'path': self.name, 'bytes': self.part_size, 'sha256': self.part_hash.hexdigest()})

    def flush(self):
        if self.file is not None:
            self.file.flush()


class HashReader:
    def __init__(self, source):
        self.source = source; self.h = hashlib.sha256(); self.size = 0

    def read(self, n=-1):
        data = self.source.read(n)
        self.h.update(data); self.size += len(data)
        return data


def pack(campaign_root, selection, output, shard_bytes=MAX_SHARD):
    require(type(shard_bytes) is int and 1 <= shard_bytes <= MAX_SHARD, 'SHARD_SIZE_LIMIT')
    selection = Path(selection)
    raw = small_bytes(selection.parent, selection.name)
    doc, rows = selection_records(raw)
    output = Path(output)
    require(not output.exists() and not output.is_symlink(), 'NEW_ARCHIVE_DIRECTORY_REQUIRED')
    # Preflight all bytes first; the streaming pass checks the exact bytes added again.
    for row in rows:
        with regular_file(campaign_root, row['path']) as f:
            require(hash_stream(f) == (row['bytes'], row['sha256']), 'SOURCE_SHA:' + row['path'])
    fd = directory_fd(output, create=True); os.close(fd)
    with (output / 'selection.json').open('xb') as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())
    writer = ShardWriter(output, shard_bytes)
    try:
        with gzip.GzipFile(filename='', mode='wb', fileobj=writer, mtime=0, compresslevel=6) as compressed:
            with tarfile.open(fileobj=compressed, mode='w|', format=tarfile.PAX_FORMAT, bufsize=CHUNK) as tar:
                for row in rows:
                    with regular_file(campaign_root, row['path']) as source:
                        require(os.fstat(source.fileno()).st_size == row['bytes'], 'SOURCE_SIZE_CHANGED')
                        reader = HashReader(source)
                        member = tarfile.TarInfo(row['path']); member.size = row['bytes']
                        member.mode = 0o644; member.mtime = 0; member.uid = member.gid = 0
                        tar.addfile(member, reader)
                        require((reader.size, reader.h.hexdigest()) == (row['bytes'], row['sha256'])
                                and not source.read(1), 'SOURCE_CHANGED:' + row['path'])
    finally:
        writer.finish_part()
    manifest = {'schema_version': ARCHIVE_SCHEMA, 'campaign_id': doc['campaign_id'],
                'format': 'tar+gzip', 'selection_path': 'selection.json',
                'selection_bytes': len(raw), 'selection_sha256': hashlib.sha256(raw).hexdigest(),
                'file_count': len(rows), 'uncompressed_file_bytes': sum(x['bytes'] for x in rows),
                'archive_bytes': writer.total, 'archive_sha256': writer.total_hash.hexdigest(),
                'shard_bytes_max': shard_bytes, 'parts': writer.parts,
                'implementation_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    with (output / 'manifest.json').open('x', encoding='utf-8') as f:
        json.dump(manifest, f, sort_keys=True, ensure_ascii=False, indent=2); f.write('\n')
        f.flush(); os.fsync(f.fileno())
    return manifest


class ShardReader:
    def __init__(self, archive, parts):
        self.archive, self.parts = archive, iter(parts); self.file = None

    def read(self, n=-1):
        require(n >= 0, 'UNBOUNDED_ARCHIVE_READ')
        chunks = []; remaining = n
        while remaining:
            if self.file is None:
                row = next(self.parts, None)
                if row is None:
                    break
                self.file = regular_file(self.archive, row['path'])
            data = self.file.read(remaining)
            if not data:
                self.file.close(); self.file = None
            else:
                chunks.append(data); remaining -= len(data)
        return b''.join(chunks)

    def close(self):
        if self.file is not None:
            self.file.close(); self.file = None


def archive_contract(archive):
    doc = unique_json(small_bytes(archive, 'manifest.json'))
    require(doc.get('schema_version') == ARCHIVE_SCHEMA and doc.get('format') == 'tar+gzip', 'ARCHIVE_SCHEMA')
    require(doc.get('selection_path') == 'selection.json', 'SELECTION_PATH')
    raw = small_bytes(archive, 'selection.json')
    require(len(raw) == doc.get('selection_bytes') and hashlib.sha256(raw).hexdigest() == doc.get('selection_sha256'), 'SELECTION_BINDING')
    selected, rows = selection_records(raw)
    require(doc.get('campaign_id') == selected['campaign_id'] and doc.get('file_count') == len(rows)
            and doc.get('uncompressed_file_bytes') == sum(r['bytes'] for r in rows), 'ARCHIVE_SELECTION_IDENTITY')
    parts = doc.get('parts'); cap = doc.get('shard_bytes_max')
    require(type(cap) is int and 1 <= cap <= MAX_SHARD and isinstance(parts, list) and parts, 'ARCHIVE_PARTS')
    total = 0; h = hashlib.sha256()
    for i, row in enumerate(parts):
        require(row.get('path') == f'part_{i:05d}.tar.gz.part', 'PART_ORDER_OR_PATH')
        require(type(row.get('bytes')) is int and 0 < row['bytes'] <= cap, 'PART_BYTES')
        ph = hashlib.sha256(); size = 0
        with regular_file(archive, row['path']) as f:
            for chunk in iter(lambda: f.read(CHUNK), b''):
                size += len(chunk); h.update(chunk); ph.update(chunk)
        require(size == row['bytes'] and ph.hexdigest() == row.get('sha256'), 'PART_SHA:' + row['path'])
        total += size
    require(total == doc.get('archive_bytes') and h.hexdigest() == doc.get('archive_sha256'), 'ARCHIVE_SHA')
    return doc, rows


def existing_matches(destination, row):
    try:
        with regular_file(destination, row['path']) as f:
            require(hash_stream(f) == (row['bytes'], row['sha256']), 'DESTINATION_CONFLICT:' + row['path'])
        return True
    except FileNotFoundError:
        return False


def materialize(destination, row, source):
    parts = safe_path(row['path']); parent = directory_fd(destination, parts[:-1], create=True)
    temporary = '.rebuild-' + uuid.uuid4().hex + '.tmp'
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=parent)
        with os.fdopen(fd, 'wb') as f:
            h = hashlib.sha256(); size = 0
            for chunk in iter(lambda: source.read(CHUNK), b''):
                f.write(chunk); h.update(chunk); size += len(chunk)
            require((size, h.hexdigest()) == (row['bytes'], row['sha256']), 'MEMBER_SHA:' + row['path'])
            f.flush(); os.fsync(f.fileno())
        try:
            os.link(temporary, parts[-1], src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
            os.fsync(parent)
        except FileExistsError:
            require(existing_matches(destination, row), 'DESTINATION_RACE')
    finally:
        try:
            os.unlink(temporary, dir_fd=parent)
        except FileNotFoundError:
            pass
        os.close(parent)


def tar_pass(archive, doc, rows, destination, apply=False):
    seen = set(); by_path = {r['path']: r for r in rows}; existing = 0
    reader = ShardReader(archive, doc['parts'])
    try:
        with gzip.GzipFile(fileobj=reader, mode='rb') as compressed:
            with tarfile.open(fileobj=compressed, mode='r|', bufsize=CHUNK) as tar:
                for member in tar:
                    safe_path(member.name)
                    require(member.type == tarfile.REGTYPE and not member.issparse(), 'REGULAR_MEMBER_REQUIRED')
                    require(member.name in by_path and member.name not in seen, 'MEMBER_SET')
                    row = by_path[member.name]; seen.add(member.name)
                    require(member.size == row['bytes'], 'MEMBER_SIZE')
                    present = existing_matches(destination, row)
                    source = tar.extractfile(member)
                    require(source is not None, 'MEMBER_READ')
                    with source:
                        if apply and not present:
                            materialize(destination, row, source)
                        else:
                            require(hash_stream(source) == (row['bytes'], row['sha256']), 'MEMBER_SHA:' + member.name)
                    existing += int(present)
                require(not tar.fileobj.buf.strip(b'\0'), 'TRAILING_ARCHIVE_DATA')
            # Force gzip footer/CRC validation; reject non-padding trailing decompressed bytes.
            for tail in iter(lambda: compressed.read(CHUNK), b''):
                require(not tail.strip(b'\0'), 'TRAILING_ARCHIVE_DATA')
        require(seen == set(by_path), 'MISSING_MEMBER')
    finally:
        reader.close()
    return existing


def restore(archive, destination, verify=False):
    doc, rows = archive_contract(archive)
    existing = tar_pass(archive, doc, rows, destination)
    if not verify:
        tar_pass(archive, doc, rows, destination, apply=True)
        for row in rows:
            require(existing_matches(destination, row), 'RESTORE_POSTCHECK')
    return {'state': 'VERIFIED' if verify else 'RESTORED', 'file_count': len(rows),
            'file_bytes': sum(r['bytes'] for r in rows), 'existing_identical': existing,
            'materialized': 0 if verify else len(rows) - existing,
            'missing_before_restore': len(rows) - existing, 'archive_sha256': doc['archive_sha256'],
            'selection_sha256': doc['selection_sha256']}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='command', required=True)
    q = sub.add_parser('pack'); q.add_argument('--campaign-root', required=True)
    q.add_argument('--selection', required=True); q.add_argument('--output', required=True)
    q.add_argument('--shard-bytes', type=int, default=MAX_SHARD)
    q = sub.add_parser('restore'); q.add_argument('--archive', required=True)
    q.add_argument('--destination', required=True); q.add_argument('--verify', action='store_true')
    a = p.parse_args()
    result = pack(a.campaign_root, a.selection, a.output, a.shard_bytes) if a.command == 'pack' else restore(a.archive, a.destination, a.verify)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
