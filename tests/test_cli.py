import subprocess
import sys
from pathlib import Path

import pytest

from streamable_archive.cli import _confirm_delete_target


def test_module_help_is_available() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "streamable_archive", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert "pack" in result.stdout
    assert "fetch" in result.stdout


def test_pack_help_is_available() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "streamable_archive", "pack", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert "source_dir" in result.stdout
    assert "output_prefix" in result.stdout


def test_target_delete_requires_confirmation(monkeypatch, tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    (target / "old.txt").write_text("old", encoding="utf-8")
    monkeypatch.setattr("builtins.input", lambda _: "n")

    assert _confirm_delete_target(target, delete_existing=False) is False
    assert (target / "old.txt").read_text(encoding="utf-8") == "old"


def test_target_delete_removes_all_contents_after_confirmation(monkeypatch, tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    (target / "old.txt").write_text("old", encoding="utf-8")
    (target / "nested").mkdir()
    (target / "nested" / "old.bin").write_bytes(b"old")
    monkeypatch.setattr("builtins.input", lambda _: "yes")

    assert _confirm_delete_target(target, delete_existing=False) is True
    assert list(target.iterdir()) == []


def test_target_delete_flag_skips_prompt(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    (target / "old.txt").write_text("old", encoding="utf-8")

    assert _confirm_delete_target(target, delete_existing=True) is True
    assert list(target.iterdir()) == []


def test_target_file_is_rejected(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.write_text("not a directory", encoding="utf-8")

    with pytest.raises(ValueError, match="not a directory"):
        _confirm_delete_target(target, delete_existing=False)


    result = subprocess.run(
        [sys.executable, "-m", "streamable_archive", "unknown"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert result.stderr
