"""CUSTOM step: safe intake of a file dump (GAIK does not unpack archives).

What it does
  - walks the dump folder and unpacks zip, tar (also .gz/.bz2/.xz) and 7z archives
    recursively, found by CONTENT, not by file name (a zip named .pdf is unpacked);
  - Office files (docx, xlsx, pptx, odt) are zip containers but are documents, not archives;
  - enforces limits: total unpacked size, file count, nesting depth, compression
    ratio per entry, size of a single file (also while streaming, never trusting
    the sizes an archive declares);
  - blocks path traversal ("../", absolute paths, drive letters) and every link
    (symlink / hardlink) in tar and zip archives;
  - never executes anything: files are only read as bytes and written under work_dir;
  - SHA-256 and original path for every file; exact duplicates are skipped;
  - staged files get a unique hash-based name (SourceNormalizer uses the file name
    as its citation key and refuses two files with the same name).

Standard library only (py7zr is optional and only used for 7z).
"""

from __future__ import annotations

import hashlib
import re
import shutil
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

LIMITS = {
    "max_total_unpacked_bytes": 1 * 1024**3,   # 1 GiB over the whole dump
    "max_file_count": 5000,                    # files staged + entries seen
    "max_nesting_depth": 5,                    # archive inside archive inside ...
    "max_compression_ratio_per_entry": 100,    # unpacked size / packed size
    "max_single_file_bytes": 100 * 1024**2,    # 100 MiB, same as gaik's default
}

_CHUNK = 1024 * 256
_OFFICE_MARKERS = ("[Content_Types].xml", "mimetype")
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(_CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def archive_kind(path: Path) -> str | None:
    """'zip' | 'tar' | '7z' when the CONTENT is an archive, else None."""
    try:
        with open(path, "rb") as f:
            head = f.read(8)
    except OSError:
        return None
    if head.startswith(b"7z\xbc\xaf\x27\x1c"):
        return "7z"
    if head[:4] in (b"PK\x03\x04", b"PK\x05\x06"):
        try:
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
        except (zipfile.BadZipFile, OSError):
            return "zip"  # corrupted archive: reported when opened
        if any(m in names for m in _OFFICE_MARKERS):
            return None  # docx / xlsx / pptx / odt: a document
        return "zip"
    try:
        if tarfile.is_tarfile(path):
            return "tar"
    except OSError:
        return None
    return None


def safe_member_name(name: str) -> str | None:
    """A relative, clean POSIX path, or None when the name is unsafe."""
    raw = name.replace("\\", "/")
    if not raw or raw.startswith("/") or re.match(r"^[A-Za-z]:", raw) or "\x00" in raw:
        return None
    parts = PurePosixPath(raw).parts
    if any(p in ("..", "") for p in parts):
        return None
    return "/".join(p for p in parts if p != ".")


class IntakeLimitError(Exception):
    """A limit was hit; the whole dump stops (zip-bomb protection)."""


class Intake:
    def __init__(self, work_dir: Path, limits: dict | None = None):
        self.work = Path(work_dir)
        self.work.mkdir(parents=True, exist_ok=True)
        self.limits = dict(LIMITS, **(limits or {}))
        self.files: list[dict] = []        # staged files
        self.rejected: list[dict] = []     # blocked / unreadable entries
        self.duplicates: list[dict] = []   # exact duplicates skipped
        self.archives: list[dict] = []     # archives that were unpacked
        self._seen: dict[str, str] = {}    # sha256 -> staged name
        self._total = 0
        self._entries = 0
        self.stopped_reason: str | None = None

    # ------------------------------------------------------------------ public
    def add_dump(self, root: Path) -> None:
        root = Path(root)
        paths = [root] if root.is_file() else sorted(p for p in root.rglob("*"))
        for p in paths:
            if p.is_symlink():
                self._reject(str(p.relative_to(root)) if root.is_dir() else p.name,
                             "symbolic link not followed")
                continue
            if not p.is_file() or p.name.startswith("."):
                continue
            original = p.relative_to(root).as_posix() if root.is_dir() else p.name
            try:
                self.add_file(p, original, depth=0)
            except IntakeLimitError as exc:
                self.stopped_reason = str(exc)
                self._reject(original, f"intake stopped: {exc}")
                break

    def add_file(self, src: Path, original: str, depth: int) -> None:
        """Register one file from disk (the dump itself or something already extracted)."""
        self._count_entry(original)
        kind = archive_kind(src)
        if kind:
            self._unpack(src, kind, original, depth)
            return
        size = src.stat().st_size
        if size > self.limits["max_single_file_bytes"]:
            self._reject(original, f"larger than {self.limits['max_single_file_bytes']} bytes")
            return
        self._stage_copy(src, original)

    # --------------------------------------------------------------- internals
    def _count_entry(self, original: str) -> None:
        self._entries += 1
        if self._entries > self.limits["max_file_count"]:
            raise IntakeLimitError(f"more than {self.limits['max_file_count']} files")

    def _reject(self, original: str, reason: str) -> None:
        self.rejected.append({"original_path": original, "reason": reason})

    def _add_bytes_total(self, n: int) -> None:
        self._total += n
        if self._total > self.limits["max_total_unpacked_bytes"]:
            raise IntakeLimitError(
                f"unpacked data exceeds {self.limits['max_total_unpacked_bytes']} bytes")

    def _register(self, tmp: Path, original: str) -> None:
        """Hash a finished temp file and move it under a unique staged name."""
        digest = sha256_file(tmp)
        if digest in self._seen:
            self.duplicates.append({"original_path": original, "sha256": digest,
                                    "duplicate_of": self._seen[digest]})
            tmp.unlink(missing_ok=True)
            return
        base = _SAFE_NAME.sub("_", Path(original.split("!")[-1]).name)[-60:] or "file"
        staged_name = f"{digest[:10]}_{base}"
        target = self.work / "files" / staged_name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(tmp), target)
        self._seen[digest] = staged_name
        self.files.append({"staged_name": staged_name, "staged_path": str(target),
                           "original_path": original, "sha256": digest,
                           "size": target.stat().st_size})

    def _stage_copy(self, src: Path, original: str) -> None:
        self._add_bytes_total(src.stat().st_size)
        tmp = self.work / "tmp" / f"c{len(self.files)}_{self._entries}"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, tmp)
        self._register(tmp, original)

    def _write_limited(self, reader, tmp: Path, packed_size: int | None, original: str) -> bool:
        """Stream reader -> tmp with the limits enforced on the REAL bytes."""
        max_single = self.limits["max_single_file_bytes"]
        ratio = self.limits["max_compression_ratio_per_entry"]
        written = 0
        tmp.parent.mkdir(parents=True, exist_ok=True)
        with open(tmp, "wb") as out:
            while True:
                chunk = reader.read(_CHUNK)
                if not chunk:
                    break
                written += len(chunk)
                self._add_bytes_total(len(chunk))
                if written > max_single:
                    out.close()
                    tmp.unlink(missing_ok=True)
                    self._reject(original, f"entry larger than {max_single} bytes")
                    return False
                if packed_size and written > 1024 * 1024 and written / max(packed_size, 1) > ratio:
                    out.close()
                    tmp.unlink(missing_ok=True)
                    self._reject(original, f"compression ratio above {ratio} (zip-bomb protection)")
                    return False
                out.write(chunk)
        return True

    def _handle_extracted(self, tmp: Path, original: str, depth: int) -> None:
        kind = archive_kind(tmp)
        if kind:
            self._unpack(tmp, kind, original, depth)
            tmp.unlink(missing_ok=True)
        else:
            self._register(tmp, original)

    def _unpack(self, path: Path, kind: str, original: str, depth: int) -> None:
        if depth + 1 > self.limits["max_nesting_depth"]:
            self._reject(original, f"archive nested deeper than {self.limits['max_nesting_depth']} levels")
            return
        self.archives.append({"original_path": original, "kind": kind, "depth": depth + 1})
        try:
            if kind == "zip":
                self._unpack_zip(path, original, depth)
            elif kind == "tar":
                self._unpack_tar(path, original, depth)
            else:
                self._unpack_7z(path, original, depth)
        except IntakeLimitError:
            raise
        except Exception as exc:  # corrupted or encrypted archive
            self._reject(original, f"archive could not be read: {type(exc).__name__}")

    def _unpack_zip(self, path: Path, original: str, depth: int) -> None:
        ratio = self.limits["max_compression_ratio_per_entry"]
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                label = f"{original}!{info.filename}"
                if info.is_dir():
                    continue
                self._count_entry(label)
                name = safe_member_name(info.filename)
                if name is None:
                    self._reject(label, "unsafe path (traversal or absolute path)")
                    continue
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    self._reject(label, "link inside archive")
                    continue
                if info.flag_bits & 0x1:
                    self._reject(label, "encrypted entry")
                    continue
                if info.file_size > self.limits["max_single_file_bytes"]:
                    self._reject(label, "entry larger than the single-file limit")
                    continue
                if info.compress_size and info.file_size / info.compress_size > ratio \
                        and info.file_size > 1024 * 1024:
                    self._reject(label, f"compression ratio above {ratio} (zip-bomb protection)")
                    continue
                tmp = self.work / "tmp" / f"z{depth}_{self._entries}"
                with z.open(info) as reader:
                    if not self._write_limited(reader, tmp, info.compress_size, label):
                        continue
                self._handle_extracted(tmp, label, depth + 1)

    def _unpack_tar(self, path: Path, original: str, depth: int) -> None:
        with tarfile.open(path) as t:
            for member in t:
                label = f"{original}!{member.name}"
                if member.isdir():
                    continue
                self._count_entry(label)
                if member.issym() or member.islnk():
                    self._reject(label, "link inside archive")
                    continue
                if not member.isfile():
                    self._reject(label, "special file (device, fifo) not extracted")
                    continue
                if safe_member_name(member.name) is None:
                    self._reject(label, "unsafe path (traversal or absolute path)")
                    continue
                if member.size > self.limits["max_single_file_bytes"]:
                    self._reject(label, "entry larger than the single-file limit")
                    continue
                reader = t.extractfile(member)
                if reader is None:
                    continue
                tmp = self.work / "tmp" / f"t{depth}_{self._entries}"
                if self._write_limited(reader, tmp, None, label):
                    self._handle_extracted(tmp, label, depth + 1)

    def _unpack_7z(self, path: Path, original: str, depth: int) -> None:
        try:
            import py7zr  # optional local library, sends nothing anywhere
        except ModuleNotFoundError:
            self._reject(original, "7z not supported: py7zr is not installed")
            return
        with py7zr.SevenZipFile(path) as z:
            infos = [i for i in z.list() if not i.is_directory]
            for info in infos:
                label = f"{original}!{info.filename}"
                self._count_entry(label)
                if safe_member_name(info.filename) is None:
                    self._reject(label, "unsafe path (traversal or absolute path)")
                    continue
                if info.is_symlink:
                    self._reject(label, "link inside archive")
                    continue
                if info.uncompressed > self.limits["max_single_file_bytes"]:
                    self._reject(label, "entry larger than the single-file limit")
                    continue
                if info.compressed and info.uncompressed / info.compressed > \
                        self.limits["max_compression_ratio_per_entry"] and info.uncompressed > 1024 * 1024:
                    self._reject(label, "compression ratio too high (zip-bomb protection)")
                    continue
            # extract only entries that passed the checks, into the work folder
            ok = [i.filename for i in infos
                  if safe_member_name(i.filename) is not None and not i.is_symlink
                  and i.uncompressed <= self.limits["max_single_file_bytes"]]
        if not ok:
            return
        dest = self.work / "tmp" / f"7z{depth}_{self._entries}"
        dest.mkdir(parents=True, exist_ok=True)
        with py7zr.SevenZipFile(path) as z:
            z.extract(path=dest, targets=ok)
        for p in sorted(dest.rglob("*")):
            if p.is_file() and not p.is_symlink():
                label = f"{original}!{p.relative_to(dest).as_posix()}"
                self._add_bytes_total(p.stat().st_size)
                self._handle_extracted(p, label, depth + 1)
        shutil.rmtree(dest, ignore_errors=True)

    # ------------------------------------------------------------------ result
    def manifest(self) -> dict:
        return {
            "limits": self.limits,
            "files": self.files,
            "rejected": self.rejected,
            "duplicates": self.duplicates,
            "archives": self.archives,
            "total_unpacked_bytes": self._total,
            "stopped_reason": self.stopped_reason,
        }
