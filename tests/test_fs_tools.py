"""Tests for fs_tools."""

from __future__ import annotations

from pathlib import Path

import pytest

import fs_tools

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RESUME_DIR = PROJECT_ROOT / "sample_data" / "resumes"


def test_read_file_returns_text_and_metadata(tmp_path):
    path = tmp_path / "resume.txt"
    path.write_text("Jane Doe\nPython developer\n", encoding="utf-8")

    result = fs_tools.read_file(str(path))

    assert result["ok"] is True
    assert result["tool"] == "read_file"
    assert result["filepath"] == str(path)
    assert "Python developer" in result["content"]
    assert result["metadata"]["format"] == "text"
    assert result["metadata"]["extension"] == ".txt"
    assert result["metadata"]["word_count"] == 4
    assert result["metadata"]["line_count"] >= 2


def test_read_file_missing_file_returns_error(tmp_path):
    result = fs_tools.read_file(str(tmp_path / "missing.txt"))

    assert result["ok"] is False
    assert result["error"]["code"] == "file_not_found"


def test_read_file_rejects_a_directory(tmp_path):
    result = fs_tools.read_file(str(tmp_path))

    assert result["ok"] is False
    assert result["error"]["code"] == "not_a_file"


def test_read_file_rejects_unsupported_extension(tmp_path):
    path = tmp_path / "image.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n")

    result = fs_tools.read_file(str(path))

    assert result["ok"] is False
    assert result["error"]["code"] == "unsupported_format"


@pytest.mark.parametrize(
    "filename",
    [
        "resume_ana_torres.docx",
        "resume_david_kim.txt",
        "resume_john_doe.pdf",
        "resume_marcus_lee.pdf",
        "resume_priya_sharma.docx",
        "resume_sofia_ivanova.txt",
    ],
)
def test_sample_resumes_are_readable(filename):
    result = fs_tools.read_file(str(RESUME_DIR / filename))

    assert result["ok"] is True, result
    assert result["content"].strip()
    assert result["metadata"]["format"] in {"pdf", "docx", "text"}


def test_list_files_is_sorted_and_skips_directories(tmp_path):
    (tmp_path / "b.txt").write_text("b", encoding="utf-8")
    (tmp_path / "A.txt").write_text("a", encoding="utf-8")
    (tmp_path / "photo.PDF").write_bytes(b"%PDF-1.4")
    (tmp_path / "nested").mkdir()

    result = fs_tools.list_files(str(tmp_path))

    assert isinstance(result, list)
    assert [item["name"] for item in result] == ["A.txt", "b.txt", "photo.PDF"]
    assert all(item["path"].startswith(str(tmp_path)) for item in result)


def test_list_files_filters_by_extension_case_insensitively(tmp_path):
    (tmp_path / "notes.txt").write_text("notes", encoding="utf-8")
    (tmp_path / "resume.PDF").write_bytes(b"%PDF-1.4")

    assert [item["name"] for item in fs_tools.list_files(str(tmp_path), "pdf")] == [
        "resume.PDF"
    ]
    assert [item["name"] for item in fs_tools.list_files(str(tmp_path), ".PDF")] == [
        "resume.PDF"
    ]
    assert [item["name"] for item in fs_tools.list_files(str(tmp_path), "txt")] == [
        "notes.txt"
    ]


def test_list_files_recurses_only_when_asked(tmp_path):
    (tmp_path / "top.txt").write_text("top", encoding="utf-8")
    nested = tmp_path / "nested"
    nested.mkdir()
    (nested / "deep.docx").write_bytes(b"placeholder")

    flat = fs_tools.list_files(str(tmp_path))
    deep = fs_tools.list_files(str(tmp_path), recursive=True)

    assert [item["name"] for item in flat] == ["top.txt"]
    assert [item["name"] for item in deep] == ["deep.docx", "top.txt"]


def test_list_files_missing_directory_returns_empty_list(tmp_path):
    assert fs_tools.list_files(str(tmp_path / "does-not-exist")) == []


def test_write_file_creates_parents_and_reports_metadata(tmp_path):
    target = tmp_path / "summaries" / "nested" / "note.md"
    content = "# Summary\n\nJane knows Python.\n"

    result = fs_tools.write_file(str(target), content)

    assert result["ok"] is True
    assert result["tool"] == "write_file"
    assert target.read_text(encoding="utf-8") == content
    assert result["bytes_written"] == len(content.encode("utf-8"))
    assert len(result["created_directories"]) == 2
    assert result["metadata"]["size_bytes"] == len(content.encode("utf-8"))


def test_write_file_overwrites_existing_file(tmp_path):
    target = tmp_path / "note.txt"
    target.write_text("old", encoding="utf-8")

    result = fs_tools.write_file(str(target), "new")

    assert result["ok"] is True
    assert target.read_text(encoding="utf-8") == "new"


def test_write_file_rejects_invalid_arguments(tmp_path):
    empty_path = fs_tools.write_file("", "content")
    bad_content = fs_tools.write_file(str(tmp_path / "note.txt"), 123)

    assert empty_path["ok"] is False
    assert empty_path["error"]["code"] == "invalid_path"
    assert bad_content["ok"] is False
    assert bad_content["error"]["code"] == "invalid_content"


def test_write_file_rejects_a_directory_target(tmp_path):
    target = tmp_path / "folder"
    target.mkdir()

    result = fs_tools.write_file(str(target), "content")

    assert result["ok"] is False
    assert result["error"]["code"] == "is_a_directory"


def test_write_file_rejects_a_file_as_parent(tmp_path):
    parent = tmp_path / "blocker"
    parent.write_text("not a directory", encoding="utf-8")

    result = fs_tools.write_file(str(parent / "child.txt"), "content")

    assert result["ok"] is False
    assert result["error"]["code"] == "parent_not_a_directory"


def test_search_is_case_insensitive_and_reports_line_numbers(tmp_path):
    path = tmp_path / "resume.txt"
    path.write_text(
        "Python engineer\nWe use python and PYTHON.\nC++ optional\n",
        encoding="utf-8",
    )

    result = fs_tools.search_in_file(str(path), "python")

    assert result["ok"] is True
    assert result["match_count"] == 3
    assert result["returned_matches"] == 3
    assert result["truncated"] is False
    assert result["case_sensitive"] is False
    assert [match["line"] for match in result["matches"]] == [1, 2, 2]
    assert result["matches"][0]["column"] == 1
    assert all(match["match"].lower() == "python" for match in result["matches"])


def test_search_treats_keyword_as_literal_text(tmp_path):
    path = tmp_path / "resume.txt"
    path.write_text("C++ and C# experience\n", encoding="utf-8")

    result = fs_tools.search_in_file(str(path), "C++")

    assert result["ok"] is True
    assert result["match_count"] == 1
    assert result["matches"][0]["match"] == "C++"


def test_search_reports_truncation_when_max_matches_is_small(tmp_path):
    path = tmp_path / "resume.txt"
    path.write_text("Python Python Python\n", encoding="utf-8")

    result = fs_tools.search_in_file(str(path), "Python", max_matches=1)

    assert result["ok"] is True
    assert result["match_count"] == 3
    assert result["returned_matches"] == 1
    assert result["truncated"] is True


def test_search_rejects_an_empty_keyword(tmp_path):
    path = tmp_path / "resume.txt"
    path.write_text("Python\n", encoding="utf-8")

    result = fs_tools.search_in_file(str(path), "   ")

    assert result["ok"] is False
    assert result["error"]["code"] == "invalid_keyword"


def test_search_on_missing_file_returns_read_error(tmp_path):
    result = fs_tools.search_in_file(str(tmp_path / "missing.txt"), "Python")

    assert result["ok"] is False
    assert result["error"]["code"] == "file_not_found"