"""Centralized, configuration-driven security validator for OOXML (.xlsx) workbooks.

Protects every upload, preview, import, and background parser entry point against:
- oversized compressed payloads,
- forged or excessive uncompressed member/archive sizes (ZIP bombs),
- excessive archive member counts,
- extreme compression ratios,
- unbounded decompression streams (reads in bounded chunks instead of trusting ZipInfo),
- encrypted, truncated, invalid, or malformed ZIP containers,
- archive path-traversal entries (`..`, absolute paths, drive letters).
"""

from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path
from typing import BinaryIO, Union

from app.core.config import settings

_CHUNK_BYTES = 64 * 1024
_RATIO_MIN_MEMBER_BYTES = 10_240
_OOXML_MAGIC = b"PK\x03\x04"


class WorkbookSecurityError(ValueError):
    """Raised when a workbook violates archive, size, or safety limits."""

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def _assert_safe_member_name(name: str) -> None:
    normalized = name.replace("\\", "/")
    if (
        not normalized
        or normalized.startswith("/")
        or ":" in normalized.split("/", 1)[0]
        or ".." in normalized.split("/")
    ):
        raise WorkbookSecurityError(
            "Security Error: Workbook archive contains unsafe member path.",
            status_code=400,
        )


def validate_xlsx_bytes(
    content: bytes,
    *,
    max_compressed_bytes: int | None = None,
    max_entries: int | None = None,
    max_member_bytes: int | None = None,
    max_uncompressed_bytes: int | None = None,
    max_compression_ratio: float | None = None,
    verify_decompression_bounds: bool = True,
) -> None:
    """Validate raw `.xlsx` bytes before passing them to openpyxl or any XML parser."""
    comp_limit = int(max_compressed_bytes if max_compressed_bytes is not None else settings.MAX_UPLOAD_SIZE_BYTES)
    entry_limit = int(max_entries if max_entries is not None else settings.MAX_XLSX_ZIP_ENTRIES)
    member_limit = int(max_member_bytes if max_member_bytes is not None else settings.MAX_XLSX_MEMBER_BYTES)
    total_limit = int(max_uncompressed_bytes if max_uncompressed_bytes is not None else settings.MAX_XLSX_UNCOMPRESSED_BYTES)
    ratio_limit = float(max_compression_ratio if max_compression_ratio is not None else settings.MAX_XLSX_COMPRESSION_RATIO)

    if len(content) > comp_limit:
        raise WorkbookSecurityError(
            f"Payload Error: Uploaded file exceeds maximum allowed size of {comp_limit // (1024 * 1024)}MB.",
            status_code=413,
        )
    if not content.startswith(_OOXML_MAGIC):
        raise WorkbookSecurityError(
            "Security Error: File header does not match a valid .xlsx workbook.",
            status_code=415,
        )
    _validate_zip_stream(
        io.BytesIO(content),
        entry_limit=entry_limit,
        member_limit=member_limit,
        total_limit=total_limit,
        ratio_limit=ratio_limit,
        verify_decompression_bounds=verify_decompression_bounds,
    )


def validate_xlsx_file(
    file_path: Union[str, os.PathLike[str]],
    *,
    max_compressed_bytes: int | None = None,
    max_entries: int | None = None,
    max_member_bytes: int | None = None,
    max_uncompressed_bytes: int | None = None,
    max_compression_ratio: float | None = None,
    verify_decompression_bounds: bool = True,
) -> None:
    """Validate an on-disk `.xlsx` file before passing it to openpyxl."""
    path = Path(file_path)
    comp_limit = int(max_compressed_bytes if max_compressed_bytes is not None else settings.MAX_UPLOAD_SIZE_BYTES)
    entry_limit = int(max_entries if max_entries is not None else settings.MAX_XLSX_ZIP_ENTRIES)
    member_limit = int(max_member_bytes if max_member_bytes is not None else settings.MAX_XLSX_MEMBER_BYTES)
    total_limit = int(max_uncompressed_bytes if max_uncompressed_bytes is not None else settings.MAX_XLSX_UNCOMPRESSED_BYTES)
    ratio_limit = float(max_compression_ratio if max_compression_ratio is not None else settings.MAX_XLSX_COMPRESSION_RATIO)

    if not path.is_file():
        raise WorkbookSecurityError("Workbook file does not exist.", status_code=400)
    size = path.stat().st_size
    if size > comp_limit:
        raise WorkbookSecurityError(
            f"Payload Error: Workbook file exceeds maximum allowed size of {comp_limit // (1024 * 1024)}MB.",
            status_code=413,
        )
    with path.open("rb") as fh:
        magic = fh.read(4)
        if magic != _OOXML_MAGIC:
            raise WorkbookSecurityError(
                "Security Error: File header does not match a valid .xlsx workbook.",
                status_code=415,
            )
        fh.seek(0)
        _validate_zip_stream(
            fh,
            entry_limit=entry_limit,
            member_limit=member_limit,
            total_limit=total_limit,
            ratio_limit=ratio_limit,
            verify_decompression_bounds=verify_decompression_bounds,
        )


def _validate_zip_stream(
    stream: BinaryIO,
    *,
    entry_limit: int,
    member_limit: int,
    total_limit: int,
    ratio_limit: float,
    verify_decompression_bounds: bool,
) -> None:
    try:
        with zipfile.ZipFile(stream) as zf:
            infos = zf.infolist()
            if not infos:
                raise WorkbookSecurityError(
                    "Security Error: Workbook archive is empty.",
                    status_code=400,
                )
            if len(infos) > entry_limit:
                raise WorkbookSecurityError(
                    f"Security Error: Workbook archive exceeds {entry_limit} entries.",
                    status_code=400,
                )
            header_total = 0
            seen_names: set[str] = set()
            for info in infos:
                _assert_safe_member_name(info.filename)
                canonical_name = info.filename.replace("\\", "/").casefold()
                if canonical_name in seen_names:
                    raise WorkbookSecurityError(
                        "Security Error: Workbook archive contains duplicate member path.",
                        status_code=400,
                    )
                seen_names.add(canonical_name)
                if info.flag_bits & 0x1:
                    raise WorkbookSecurityError(
                        "Security Error: Encrypted .xlsx workbooks are not supported.",
                        status_code=400,
                    )
                if info.file_size > member_limit:
                    raise WorkbookSecurityError(
                        "Security Error: Workbook member exceeds uncompressed size limit.",
                        status_code=413,
                    )
                header_total += info.file_size
                if header_total > total_limit:
                    raise WorkbookSecurityError(
                        "Security Error: Workbook expanded size exceeds safety limit.",
                        status_code=413,
                    )
                if info.file_size > _RATIO_MIN_MEMBER_BYTES:
                    if (info.file_size / max(1, info.compress_size)) > ratio_limit:
                        raise WorkbookSecurityError(
                            "Security Error: Workbook compression ratio exceeds ZIP-bomb safety limit.",
                            status_code=400,
                        )

            # Verify actual decompressed byte counts with bounded reads so forged
            # central-directory file_size headers cannot bypass memory limits.
            if verify_decompression_bounds:
                actual_total = 0
                for info in infos:
                    member_read = 0
                    with zf.open(info, "r") as member:
                        while True:
                            chunk = member.read(_CHUNK_BYTES)
                            if not chunk:
                                break
                            member_read += len(chunk)
                            actual_total += len(chunk)
                            if member_read > member_limit:
                                raise WorkbookSecurityError(
                                    "Security Error: Workbook member exceeds uncompressed size limit during decompression.",
                                    status_code=413,
                                )
                            if actual_total > total_limit:
                                raise WorkbookSecurityError(
                                    "Security Error: Workbook expanded size exceeds safety limit during decompression.",
                                    status_code=413,
                                )
                    if member_read > _RATIO_MIN_MEMBER_BYTES:
                        if (member_read / max(1, info.compress_size)) > ratio_limit:
                            raise WorkbookSecurityError(
                                "Security Error: Workbook actual compression ratio exceeds ZIP-bomb safety limit.",
                                status_code=400,
                            )
    except WorkbookSecurityError:
        raise
    except (zipfile.BadZipFile, zipfile.LargeZipFile, RuntimeError, ValueError, OSError) as exc:
        raise WorkbookSecurityError(
            "Security Error: Invalid or corrupted .xlsx ZIP container.",
            status_code=415,
        ) from exc
