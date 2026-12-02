"""Filesystem tools used by the assistant."""

from __future__ import annotations

import bisect
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

__all__ = ["read_file", "list_files", "write_file", "search_in_file", "SUPPORTED_READ_EXTENSIONS"]

SUPPORTED_READ_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".csv", ".json", ".log"}
_TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".json", ".log"}

# Protect memory and the model context.
MAX_READ_BYTES = 15 * 1024 * 1024


class ExtractionError(Exception):
    """Extraction failure that maps to a stable error code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _error(tool: str, code: str, message: str, **details: Any) -> dict[str, Any]:
    """Build a failure response."""
    result: dict[str, Any] = {
        "ok": False,
        "tool": tool,
        "error": {"code": code, "message": message},
    }
    if details:
        result["error"].update(details)
    return result


def _iso(timestamp: float) -> str:
    """Convert a timestamp to ISO-8601 UTC."""
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat(timespec="seconds")


def _file_metadata(path: Path) -> dict[str, Any]:
    """Return common file metadata."""
    stat = path.stat()
    return {
        "name": path.name,
        "extension": path.suffix.lower(),
        "size_bytes": stat.st_size,
        "modified": _iso(stat.st_mtime),
        "modified_local": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
    }

def _normalize_extension(extension: str | None) -> str | None:
    """Normalise 'pdf', '.pdf', and '.PDF' to '.pdf'."""
    if extension is None:
        return None

    extension = extension.strip().lower()
    if not extension:
        return None

    if not extension.startswith('.'):
        extension = "." + extension

    return extension

def _decode_text(path: Path) -> tuple[str, str]:
    """Decode text using the first supported encoding."""
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8 (errors=replace)"


def _extract_pdf(path: Path) -> tuple[str, dict[str, Any]]:
    """Extract text from a PDF."""
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError(
            "pypdf is not installed. Run: pip install -r requirements.txt"
        ) from exc

    reader = PdfReader(str(path))
    info: dict[str, Any] = {"format": "pdf", "pages": len(reader.pages)}

    if reader.is_encrypted:
        try:
            unlocked = reader.decrypt("")
        except Exception as exc:
            raise ExtractionError(
                "pdf_encrypted", "PDF is password-protected and could not be opened"
            ) from exc
        if not unlocked:
            raise ExtractionError(
                "pdf_encrypted", "PDF is password-protected and could not be opened"
            )

    pages: list[str] = []
    empty_pages = 0
    for page in reader.pages:
        text = page.extract_text() or ""
        if text.strip():
            pages.append(text.strip())
        else:
            empty_pages += 1

    if empty_pages:
        info["empty_pages"] = empty_pages

    content = "\n\n".join(pages)
    if not content.strip():
        info["warning"] = (
            "No selectable text found. This PDF may be a scanned image and "
            "would need OCR before it can be read."
        )

    return content, info


def _extract_docx(path: Path) -> tuple[str, dict[str, Any]]:
    """Extract paragraphs and table cells from a DOCX file."""
    try:
        from docx import Document
    except ImportError as exc:
        raise RuntimeError(
            "python-docx is not installed. Run: pip install -r requirements.txt"
        ) from exc

    document = Document(str(path))
    parts: list[str] = []

    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text:
            parts.append(text)

    table_cells = 0
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))
                table_cells += len(cells)

    core = document.core_properties
    info: dict[str, Any] = {
        "format": "docx",
        "paragraphs": len(document.paragraphs),
        "tables": len(document.tables),
        "table_cells": table_cells,
    }
    if core.author:
        info["author"] = core.author
    if core.title:
        info["title"] = core.title

    return "\n".join(parts), info


def _extract_text(path: Path) -> tuple[str, str, dict[str, Any]]:
    """Extract text based on the file suffix."""
    suffix = path.suffix.lower()

    if suffix == ".pdf":
        content, info = _extract_pdf(path)
        return content, "pdf", info

    if suffix == ".docx":
        content, info = _extract_docx(path)
        return content, "docx", info

    if suffix in _TEXT_EXTENSIONS:
        content, encoding = _decode_text(path)
        return content, "text", {"format": "text", "encoding": encoding}

    raise ExtractionError(
        "unsupported_format",
        f"Unsupported file type {suffix or '(none)'}. "
        f"Supported: {', '.join(sorted(SUPPORTED_READ_EXTENSIONS))}",
    )


def read_file(filepath: str) -> dict:
    """Read a supported file and return text plus metadata."""
    tool = "read_file"

    try:
        path = Path(filepath).expanduser()

        if not path.exists():
            return _error(
                tool,
                "file_not_found",
                f"No file at {filepath!r}",
                filepath=str(filepath),
            )

        if not path.is_file():
            return _error(
                tool,
                "not_a_file",
                f"{filepath!r} is a directory, not a file",
                filepath=str(filepath),
            )

        size = path.stat().st_size
        if size > MAX_READ_BYTES:
            return _error(
                tool,
                "file_too_large",
                f"File is {size} bytes; limit is {MAX_READ_BYTES} bytes",
                filepath=str(filepath),
                size_bytes=size,
                max_bytes=MAX_READ_BYTES,
            )

        content, fmt, format_info = _extract_text(path)

        metadata = {
            **_file_metadata(path),
            **format_info,
            "char_count": len(content),
            "word_count": len(content.split()),
            "line_count": content.count("\n") + (1 if content else 0),
        }

        return {
            "ok": True,
            "tool": tool,
            "filepath": str(path),
            "content": content,
            "metadata": metadata,
        }

    except ExtractionError as exc:
        return _error(
            tool,
            exc.code,
            str(exc),
            filepath=str(filepath),
        )

    except Exception as exc:
        return _error(
            tool,
            "read_failed",
            str(exc),
            filepath=str(filepath),
            exception=type(exc).__name__,
        )

def list_files(
    directory: str,
    extension: str = None,
    *,
    recursive: bool = False,
) -> list:
    """List files in a directory, optionally filtered by extension.

    Returns a list, so a missing or unreadable directory produces [].
    The wrapper in llm_file_assistant.py reports that case as an error.
    """
    wanted = _normalize_extension(extension)
    root = Path(directory).expanduser()

    if not root.is_dir():
        return []

    try:
        candidates = list(root.rglob('*') if recursive else root.iterdir())
    except OSError:
        return []

    files: list[dict[str, Any]] = []

    for path in candidates:
        try:
            if not path.is_file():
                continue

            if wanted is not None and path.suffix.lower() != wanted:
                continue

            files.append({"path": str(path), **_file_metadata(path)})
        except OSError:
            # A file can disappear between iteration and stat(), or be
            # unreadable. Skip it rather than failing the whole listing.
            continue
    
    files.sort(key=lambda item: item["name"].casefold())
    return files

def write_file(filepath: str, content: str) -> dict:
    """Write UTF-8 text and create missing parent directories.

    The file is written to a temporary file and moved into place with
    os.replace(), so a failure does not leave a partially written file.
    Existing files are overwritten.
    """
    tool = "write_file"

    try:
        if not isinstance(filepath, str) or not filepath.strip():
            return _error(
                tool,
                "invalid_path",
                "filepath must be a non-empty string",
            )

        if not isinstance(content, str):
            return _error(
                tool,
                "invalid_content",
                "content must be a string",
                filepath=filepath,
            )

        path = Path(filepath).expanduser()

        if path.exists() and path.is_dir():
            return _error(
                tool,
                "is_a_directory",
                f"{filepath!r} is a directory, not a file",
                filepath=filepath,
            )

        parent = path.parent

        if parent.exists() and not parent.is_dir():
            return _error(
                tool,
                "parent_not_a_directory",
                f"Parent path {str(parent)!r} is not a directory",
                filepath=filepath,
            )

        # Find the nearest existing ancestor so we can report created dirs.
        missing: list[str] = []
        probe = parent
        while not probe.exists():
            missing.append(str(probe))
            if probe == probe.parent:  # reached filesystem root
                break
            probe = probe.parent

        if not probe.is_dir():
            return _error(
                tool,
                "parent_not_a_directory",
                f"Ancestor path {str(probe)!r} is not a directory",
                filepath=filepath,
            )

        parent.mkdir(parents=True, exist_ok=True)

        encoded = content.encode("utf-8")
        fd, temp_name = tempfile.mkstemp(
            dir=str(parent),
            prefix=f".{path.name}.",
            suffix=".tmp",
        )

        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())

            os.replace(temp_name, path)
        except Exception:
            # Remove the temporary file if the replacement fails.
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise

        return {
            "ok": True,
            "tool": tool,
            "filepath": str(path),
            "bytes_written": len(encoded),
            "encoding": "utf-8",
            "created_directories": [p for p in reversed(missing) if p],
            "metadata": _file_metadata(path),
        }

    except Exception as exc:
        return _error(
            tool,
            "write_failed",
            str(exc),
            filepath=str(filepath),
            exception=type(exc).__name__,
        )

def search_in_file(
    filepath: str,
    keyword: str,
    *,
    context_chars: int = 80,
    max_matches: int = 20,
) -> dict:
    """Search a file for literal, case-insensitive text.

    Returns line numbers, columns, and a context snippet for each match.
    """
    tool = "search_in_file"

    if not isinstance(keyword, str) or not keyword.strip():
        return _error(
            tool,
            "invalid_keyword",
            "keyword must be a non-empty string",
            filepath=str(filepath),
        )

    try:
        context_chars = max(0, min(int(context_chars), 1000))
        max_matches = max(1, min(int(max_matches), 200))
    except (TypeError, ValueError):
        return _error(
            tool,
            "invalid_arguments",
            "context_chars and max_matches must be integers",
            filepath=str(filepath),
        )

    # read_file handles PDF, DOCX, and text extraction.
    read_result = read_file(filepath)
    if not read_result.get("ok"):
        source_error = read_result.get("error", {})
        return _error(
            tool,
            source_error.get("code", "read_failed"),
            source_error.get("message", "Could not read file"),
            filepath=str(filepath),
            keyword=keyword,
        )

    content: str = read_result["content"]

    pattern = re.compile(re.escape(keyword), re.IGNORECASE)

    # Map character offsets to line numbers.
    line_starts = [0]
    for newline in re.finditer("\n", content):
        line_starts.append(newline.end())

    matches: list[dict[str, Any]] = []
    total = 0

    for found in pattern.finditer(content):
        total += 1

        if len(matches) >= max_matches:
            continue

        start, end = found.start(), found.end()

        line_number = bisect.bisect_right(line_starts, start)
        line_start = line_starts[line_number - 1]
        column = start - line_start + 1

        window_start = max(0, start - context_chars)
        window_end = min(len(content), end + context_chars)
        snippet = re.sub(r"\s+", " ", content[window_start:window_end]).strip()

        if window_start > 0:
            snippet = "…" + snippet
        if window_end < len(content):
            snippet = snippet + "…"

        matches.append(
            {
                "line": line_number,
                "column": column,
                "match": found.group(0),
                "context": snippet,
            }
        )

    return {
        "ok": True,
        "tool": tool,
        "filepath": str(read_result["filepath"]),
        "keyword": keyword,
        "case_sensitive": False,
        "match_count": total,
        "returned_matches": len(matches),
        "truncated": total > len(matches),
        "matches": matches,
        "metadata": read_result["metadata"],
    }