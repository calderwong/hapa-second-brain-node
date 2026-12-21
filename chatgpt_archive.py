"""Private, read-only OpenAI export adapter and resumable integrity receipts.

No extraction, network calls, code execution from the ZIP or implicit discovery.
The provider manifest and a CRC are internal checks, not external coverage proof.
"""
from __future__ import annotations
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path, PurePosixPath
import argparse
import fcntl
import json
import os
import re
import shutil
import sqlite3
import stat
import time
import uuid
import zipfile

MIB = 1024**2
GIB = 1024**3
ADAPTER = 'chatgpt.archive/1'
PROFILE = 'hapa-exact-text-parts/1'
WORD_RULE = 'unicode-white-space-15.1-runs/1'
WORDS = re.compile(r'[^\u0009-\u000D\u0020\u0085\u00A0\u1680\u2000-\u200A\u2028\u2029\u202F\u205F\u3000]+')
SHARD = re.compile(r'conversations(?:-[0-9]+)?\.json\Z')


def require(test, code):
    if not test:
        raise ValueError(code)


def opaque(prefix):
    return prefix + ':' + uuid.uuid4().hex


def now():
    return datetime.now(timezone.utc).isoformat()


def utc(ts):
    if ts is None:
        return None
    require(type(ts) in (float, int), 'non_numeric_source_clock')
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def encode(v):
    return json.dumps(v, ensure_ascii=False, allow_nan=False, separators=(',', ':'), sort_keys=True)


def digest(v):
    return sha256(v if isinstance(v, bytes) else v.encode()).hexdigest()


def strict_object(items):
    d = dict(items)
    require(len(d) == len(items), 'duplicate_json_key')
    return d


def parse(b):
    return json.loads(b, object_pairs_hook=strict_object,
                      parse_constant=lambda _: require(False, 'invalid_json_number'))


def write(path, data):
    temp = path.with_name('.' + path.name + '.partial')
    with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600), 'wb') as out:
        out.write((encode(data) + '\n').encode())
        out.flush()
        os.fsync(out.fileno())
    os.replace(temp, path)
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def private(home):
    os.umask(0o077)
    require(home.is_absolute() and home.resolve(strict=True) == home and home.is_dir()
            and home.stat().st_uid == os.getuid() and not home.stat().st_mode & 0o077
            and all(not (p / '.git').exists() for p in (home, *home.parents)), 'private_non_git_directory_required')


@contextmanager
def lock(home):
    private(home)
    with os.fdopen(os.open(home / 'owner.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), 'a+') as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def stamp(path):
    st = path.stat()
    require(stat.S_ISREG(st.st_mode) and path.is_absolute() and path.resolve() == path, 'expected_original_regular_file')
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]


def measured(parts):
    if parts is None:
        return None
    require(isinstance(parts, (list,tuple)) and len(parts) and all(type(x) == str for x in parts), 'exact_parts_required')
    # Owner's exact-text-parts/v1 framing. Preserve the bytes and the part boundaries.
    h = sha256(b'HAPA-EXACT-TEXT-PARTS-V1\x00')
    h.update(len(parts).to_bytes(8, 'big'))
    size = chars = words = 0
    for text in parts:
        data = text.encode()
        h.update(len(data).to_bytes(8, 'big'))
        h.update(data)
        size += len(data)
        chars += len(text)
        words += len(WORDS.findall(text))
    return dict(bytes=size, characters=chars, words=words, checksum=h.hexdigest(), part_count=len(parts),
                state='measured' if chars else 'blank', profile=PROFILE, word_rule=WORD_RULE,
                tokens=None, tokenizer_ref=None)


def file_sha(path):
    with path.open('rb') as f:
        return hashlib_stream(f)[0]


def hashlib_stream(f, timeout=120):
    h = sha256()
    n = 0
    end = time.monotonic() + timeout
    while buf := f.read(4 * MIB):
        h.update(buf)
        n += len(buf)
        require(time.monotonic() < end, 'unit_deadline')
    return h.hexdigest(), n


def inspect_archive(z):
    entries = z.infolist()
    require(0 < len(entries) <= 100000 and sum(x.file_size for x in entries) <= 96*GIB, 'archive_size_limit')
    names = {}
    for i in entries:
        path = PurePosixPath(i.filename)
        require(not (i.flag_bits & 1) and i.file_size <= 512*MIB and
                not path.is_absolute() and '..' not in path.parts and '\\' not in i.filename
                and str(path) == i.filename == i.orig_filename and not stat.S_ISLNK(i.external_attr >> 16),
                'unsafe_or_unsupported_member')
        require(i.filename not in names, 'duplicate_member')
        names[i.filename] = i.file_size
    name = 'export_manifest.json'
    require(0 < names.get(name, 0) <= 32*MIB, 'missing_export_manifest')
    raw = z.read(name)
    manifest = parse(raw)
    require(manifest['version'] == 1 and manifest['manifest_file'] == name, 'unknown_manifest')
    rows = manifest['export_files']
    expected = {r['path']:r['size_bytes'] for r in rows}
    del names[name]
    require(len(rows) == len(expected) and names == expected, 'directory_manifest_mismatch')
    group = manifest['logical_files']['conversations.json']
    shards = group['files']
    require(0 < len(shards) == group.get('shard_count',1) and len(set(shards)) == len(shards)
            and set(shards) == {k for k in expected if SHARD.fullmatch(k)}
            and all(0 < expected[k] <= 256*MIB for k in shards), 'missing_or_extra_shard')
    require(0 < expected.get('user.json', 0) < MIB, 'no_account_scope')
    account = parse(z.read('user.json')).get('id')
    require(type(account) == str and account.strip(), 'unknown_account')
    return dict(manifest=digest(raw), shards=shards, account_pin=digest(account),
                members=len(entries), expanded=sum(i.file_size for i in entries),
                directory=digest(encode([[i.filename,i.file_size,i.compress_size,i.header_offset,i.CRC] for i in entries])))


def connection(path, *, readonly=False, cap=768*MIB):
    require(path.is_absolute() and not path.is_symlink() and path.parent.resolve()==path.parent, 'unsafe_database')
    db = sqlite3.connect(path.as_uri() + ('?mode=ro' if readonly else '?mode=rwc'), uri=True, timeout=4)
    db.row_factory = sqlite3.Row
    db.execute('pragma foreign_keys=on')
    db.execute('pragma temp_store=memory')
    db.execute('pragma trusted_schema=off')
    if readonly:
        db.execute('pragma query_only=on')
    else:
        db.execute('pragma synchronous=full')
        limit = cap // db.execute('pragma page_size').fetchone()[0]
        require(db.execute('pragma max_page_count='+str(limit)).fetchone()[0] <= limit, 'staging_budget')
    return db


def guard(home, deadline, reserve=60):
    require(not (home/'STOP').exists(), 'owner_stop')
    require(time.monotonic() + reserve < deadline, 'insufficient_lease')
    require(shutil.disk_usage(home).free > 100*GIB, 'storage_reserve')


def census(path, home, previous_account, seconds=1800, *, through=None):
    """One SHA unit, then <=128 MiB / 128 members per receipt. Resume only an unchanged source."""
    start = time.monotonic()
    deadline = start + min(seconds, 1800)
    with lock(home), closing(connection(home/'integrity.sqlite', cap=64*MIB)) as c:
        guard(home, deadline)
        source_stamp = stamp(path)
        require(source_stamp[2] <= 80*GIB, 'container_limit')
        with zipfile.ZipFile(path) as z:
            inventory = inspect_archive(z)
            require(digest(parse(previous_account.read_bytes())['id'])==inventory['account_pin'], 'account_mismatch')
            pin = encode(dict(path=str(path), stamp=source_stamp, adapter=ADAPTER, **inventory))
            c.executescript("""
              CREATE TABLE IF NOT EXISTS edition(singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                id TEXT UNIQUE NOT NULL, pin TEXT NOT NULL, container TEXT NOT NULL, created TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS member(pos INTEGER PRIMARY KEY, receipt TEXT UNIQUE NOT NULL,
                name TEXT UNIQUE NOT NULL, size INTEGER NOT NULL, crc INTEGER NOT NULL, sha TEXT NOT NULL);
            """)
            prior = c.execute('SELECT * FROM edition').fetchone()
            if prior:
                require(prior['pin']==pin, 'source_changed')
            else:
                h = file_sha(path)
                require(stamp(path)==source_stamp, 'source_changed')
                c.execute('INSERT INTO edition VALUES(1,?,?,?,?)', (opaque('archive'),pin,h,now()))
                c.commit()
            existing = {r['pos']:r for r in c.execute('SELECT * FROM member')}
            entries = z.infolist()
            require(set(existing)==set(range(len(existing))) and len(existing)<=len(entries), 'inventory_gap')
            batch = total = 0
            for pos, info in enumerate(entries):
                if pos in existing:
                    record = existing[pos]
                    require((record['name'],record['size'],record['crc']) ==
                            (info.filename,info.file_size,info.CRC), 'member_receipt_mismatch')
                    continue
                if pos+1 > (through or len(entries)):
                    break
                if batch and (total+info.file_size>128*MIB or batch>=128):
                    require(source_stamp==stamp(path), 'source_changed')
                    c.commit()
                    batch = total = 0
                if batch==0:
                    guard(home,deadline)
                with z.open(info) as f:
                    h, n = hashlib_stream(f)
                require(n==info.file_size, 'size_disagrees')
                c.execute('INSERT INTO member VALUES(?,?,?,?,?,?)',(pos,opaque('receipt'),info.filename,n,info.CRC,h))
                batch += 1
                total += n
            require(source_stamp==stamp(path), 'source_changed')
            c.commit()
            return summary(c, time.monotonic()-start, len(existing))


def summary(c, elapsed=0, reused=0):
    record = c.execute('SELECT * FROM edition').fetchone()
    source = parse(record['pin'])
    n,size = c.execute('SELECT COUNT(*), SUM(size) FROM member').fetchone()
    return dict(edition=record['id'], committed=n, expected=source['members'], bytes=size, reused=reused,
                verified_container_members=n==source['members'] and size==source['expanded'],
                elapsed_seconds=round(elapsed,3), provider_history_complete=None)


@contextmanager
def original(home):
    with closing(connection(home/'integrity.sqlite',readonly=True)) as c:
        require(summary(c)['verified_container_members'], 'incomplete_census')
        rec = c.execute('SELECT * FROM edition').fetchone()
        source = parse(rec['pin'])
        path = Path(source['path'])
        require(stamp(path)==source['stamp'], 'archive_changed')
        with zipfile.ZipFile(path) as z:
            require(all(source[k]==v for k,v in inspect_archive(z).items()), 'manifest_changed')
            yield c, z, source, rec
        require(stamp(path)==source['stamp'], 'archive_changed')


def member(c,z,name):
    r = c.execute('SELECT * FROM member WHERE name=?',(name,)).fetchone()
    require(r is not None and r['size']<=256*MIB, 'unregistered_member')
    raw = z.read(name)
    require(digest(raw)==r['sha'], 'changed_member')
    return parse(raw), r


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--zip', type=Path, required=True)
    ap.add_argument('--prior-account', type=Path, required=True)
    ap.add_argument('--work', type=Path, required=True)
    ap.add_argument('--seconds', type=int, default=1800)
    a = ap.parse_args()
    print(encode(census(a.zip, a.work, a.prior_account, a.seconds)))


if __name__=='__main__':
    main()
