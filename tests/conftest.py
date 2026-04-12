import re
from pathlib import Path

import pytest


@pytest.fixture
def fake_folder(tmp_path):
    """A two-level folder mimicking <Publisher>/<date - artist - album>."""
    folder = tmp_path / "Publisher" / "20231115 - The Beatles - Abbey Road"
    folder.mkdir(parents=True)
    return folder


@pytest.fixture
def common_album_regexes():
    return [
        re.compile(r"(?P<release_date>[0-9]{8}|NA) - (?P<album_artist>.*) - (?P<album>.*)"),
        re.compile(r"(?P<release_date>[0-9]{8}|NA) - (?P<album>.*)"),
    ]


@pytest.fixture
def common_track_regexes():
    return [
        re.compile(r"(?P<track_number>\d+) - (?P<artist>.*) - (?P<title>.*)"),
        re.compile(r"(?P<track_number>\d+) - (?P<title>.*)"),
        re.compile(r"(?P<track_number>Full) - (?P<artist>.*) - (?P<title>.*)"),
        re.compile(r"(?P<track_number>Full) - (?P<title>.*)"),
    ]
