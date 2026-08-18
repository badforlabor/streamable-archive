import subprocess
import sys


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


def test_unknown_command_returns_nonzero() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "streamable_archive", "unknown"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert result.stderr
