"""Recover a Dropbox ZIP without disabling overlap checks; verify and unpack HiRID.

Standard-library only. Run on an allocated Sol compute node, not soldtn.
Existing outer files are reused only after their ZIP CRC has been checked.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import struct
import tarfile
import zipfile
import zlib


def relative(name):
    p = PurePosixPath(name)
    if p.is_absolute() or ".." in p.parts or "\\" in name or "\0" in name:
        raise ValueError(f"Unsafe archive member: {name!r}")
    return Path(*p.parts)


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def crc_matches(path, info):
    if not path.is_file() or path.stat().st_size != info.file_size:
        return False
    crc = 0
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 << 20), b""):
            crc = zlib.crc32(chunk, crc)
    return (crc & 0xffffffff) == info.CRC


def destination(root, name):
    out = root / relative(name)
    if not out.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Member escapes destination: {name}")
    if out.is_symlink():
        raise ValueError(f"Destination is a symlink: {out}")
    return out


def recover_zip(archive, out, max_gib=400):
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        infos = z.infolist()
        total = sum(i.file_size for i in infos)
        if total > max_gib * (1 << 30):
            raise ValueError(f"Declared ZIP output exceeds {max_gib} GiB")
        # Check actual local-header/payload intervals independently of the installed
        # Python version. Do not infer optional data-descriptor widths (the cause
        # of some large-ZIP false positives in older Info-ZIP builds).
        intervals = []
        with open(archive, 'rb') as raw:
            for i in infos:
                raw.seek(i.header_offset); header = raw.read(30)
                if len(header) != 30 or header[:4] != b'PK\x03\x04':
                    raise zipfile.BadZipFile(f'Invalid local header: {i.filename}')
                name_len, extra_len = struct.unpack_from('<HH', header, 26)
                end = i.header_offset + 30 + name_len + extra_len + i.compress_size
                if i.header_offset < 0 or end > z.start_dir:
                    raise zipfile.BadZipFile(f'ZIP member exceeds data region: {i.filename}')
                intervals.append((i.header_offset, end, i.filename))
        intervals.sort()
        for previous, current in zip(intervals, intervals[1:]):
            if current[0] < previous[1]:
                raise zipfile.BadZipFile(f'Overlapping ZIP members: {previous[2]} and {current[2]}')
        names = set()
        for i in infos:
            # Dropbox sometimes writes an empty root directory entry named '/'.
            if i.is_dir() and i.filename in ("/", "./", ""):
                continue
            target = destination(out, i.filename)
            if target in names:
                raise ValueError(f"Duplicate ZIP destination: {i.filename}")
            names.add(target)
            if stat.S_ISLNK(i.external_attr >> 16):
                raise ValueError(f"ZIP symlink rejected: {i.filename}")
        needed = sum(i.file_size for i in infos if not i.is_dir()
                     and not crc_matches(destination(out, i.filename), i))
        if needed > shutil.disk_usage(out).free:
            raise OSError("Not enough free filesystem space for remaining ZIP members")
        print(f"ZIP: {len(infos)} members; declared output {total / (1 << 30):.2f} GiB", flush=True)
        for i in infos:
            if i.is_dir() and i.filename in ("/", "./", ""):
                continue
            target = destination(out, i.filename)
            if i.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if crc_matches(target, i):
                print("CRC OK, reuse:", i.filename, flush=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + ".extracting")
            if tmp.is_symlink():
                raise ValueError(f'Temporary destination is a symlink: {tmp}')
            print("Extract:", i.filename, flush=True)
            # ZipFile.open keeps Python's native overlap and CRC checks enabled.
            with z.open(i) as src, tmp.open("wb") as dst:
                shutil.copyfileobj(src, dst, 8 << 20)
            if not crc_matches(tmp, i):
                raise ValueError(f"ZIP CRC/size mismatch: {i.filename}")
            os.replace(tmp, target)


def verify_manifest(source):
    manifests = list(source.glob("SHA256SUMS*"))
    if len(manifests) != 1:
        raise ValueError("Expected exactly one top-level SHA256SUMS manifest")
    checked = {}
    for line in manifests[0].read_text().splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"([0-9a-fA-F]{64})\s+[* ]?(.+)", line)
        if not match:
            raise ValueError(f"Unrecognised checksum manifest line: {line[:100]}")
        expected, name = match.groups()
        path = destination(source, name)
        if not path.is_file():
            raise FileNotFoundError(f"Manifest file missing: {name}")
        got = digest(path)
        if got.lower() != expected.lower():
            raise ValueError(f"SHA256 mismatch: {name}")
        checked[str(relative(name))] = got
        print("SHA256 OK:", name, flush=True)
    if not checked:
        raise ValueError("Checksum manifest was empty")
    return checked


def unpack_tar(archive, out, sha, max_gib=400):
    out.mkdir(parents=True, exist_ok=True)
    marker = out / "EXTRACTED.json"
    if marker.exists():
        old = json.loads(marker.read_text())
        if old.get("archive_sha256") == sha and all(
            destination(out, n).is_file() and destination(out, n).stat().st_size == size
            for n, size in old.get("files", {}).items()
        ):
            print("Already unpacked:", archive.name, flush=True)
            return
    sizes = {}
    with tarfile.open(archive, "r:gz") as tar:
        members = tar.getmembers()
        seen = set()
        for m in members:
            target = destination(out, m.name)
            if not (m.isfile() or m.isdir()):
                raise ValueError(f"Non-regular tar member: {m.name}")
            if m.isfile():
                if target in seen:
                    raise ValueError(f"Duplicate tar destination: {m.name}")
                seen.add(target)
                sizes[str(relative(m.name))] = m.size
        if sum(sizes.values()) > max_gib * (1 << 30):
            raise ValueError(f"Tar output exceeds {max_gib} GiB")
        if sum(sizes.values()) > shutil.disk_usage(out).free:
            raise OSError("Not enough free filesystem space for tar output")
        for m in members:
            target = destination(out, m.name)
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + ".extracting")
            if tmp.is_symlink():
                raise ValueError(f'Temporary destination is a symlink: {tmp}')
            with tar.extractfile(m) as src, tmp.open("wb") as dst:
                shutil.copyfileobj(src, dst, 8 << 20)
            if tmp.stat().st_size != m.size:
                raise ValueError(f"Truncated tar member: {m.name}")
            os.replace(tmp, target)
            print("Unpacked:", archive.name, m.name, flush=True)
    marker.write_text(json.dumps({"archive_sha256": sha, "files": sizes}, indent=2))


def recover(root):
    candidates = [root / "downloads" / n for n in ("HiRID.zip", "HiRID.zip.part")]
    archive = next((p for p in candidates if p.is_file()), None)
    if archive is None:
        raise FileNotFoundError("No HiRID.zip or HiRID.zip.part in downloads/")
    source = root / "source"
    recover_zip(archive, source)
    hashes = verify_manifest(source)
    # One representation of each table: Parquet preferred, CSV fallback.
    wanted = ["reference_data.tar.gz"]
    for folder, stem in [("raw_stage", "observation_tables"), ("raw_stage", "pharma_records"),
                         ("merged_stage", "merged_stage"), ("imputed_stage", "imputed_stage")]:
        options = [f"{folder}/{stem}_{fmt}.tar.gz" for fmt in ("parquet", "csv")]
        found = next((p for p in options if (source / p).is_file()), None)
        if found is None:
            raise FileNotFoundError(f"Missing {stem} archive")
        wanted.append(found)
    for name in wanted:
        if name not in hashes:
            raise ValueError(f"Archive is not covered by checksum manifest: {name}")
        target = root / "tables" / Path(name).name.removesuffix(".tar.gz")
        unpack_tar(source / name, target, hashes[name])
    (root / "reports").mkdir(exist_ok=True)
    (root / "reports" / "recovery.json").write_text(json.dumps({"verified_sha256": hashes,
        "unpacked": wanted, "archive": str(archive)}, indent=2))
    print("RECOVERY COMPLETE. Tables:", root / "tables", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path(f"/scratch/{os.environ['USER']}/lpes/datasets/hirid"))
    args = p.parse_args()
    try:
        recover(args.root)
    except zipfile.BadZipFile as e:
        raise SystemExit(f"ZIP validation failed: {e}. Keep protections enabled; download the individual archives instead.")
