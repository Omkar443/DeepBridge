import errno

import pytest

from app.cli import files


def test_full_disk_does_not_truncate_configuration_or_leave_partial_key(tmp_path, monkeypatch):
    configuration = tmp_path / "configuration.json"
    configuration.write_text("EXISTING")

    def full_disk(_descriptor):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(files.os, "fsync", full_disk)
    with pytest.raises(OSError):
        files.write_text(configuration, "NEW")
    assert configuration.read_text() == "EXISTING"
    key = tmp_path / "key"
    with pytest.raises(OSError):
        files.write_text(key, "PRIVATE", replace=False)
    assert not key.exists()
    assert list(tmp_path.iterdir()) == [configuration]


def test_exclusive_key_creation_keeps_first_successful_key(tmp_path):
    key = tmp_path / "key"
    assert files.write_text(key, "FIRST", replace=False)
    assert not files.write_text(key, "SECOND", replace=False)
    assert key.read_text() == "FIRST"
    assert list(tmp_path.iterdir()) == [key]
