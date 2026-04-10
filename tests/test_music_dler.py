"""Tests for music_downloader/music_dler.py"""
import json
import re
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import music_downloader.music_dler as mdler
from music_downloader.music_dler import (
    FileCleanerPostProcessor,
    dl_hook,
    download_music,
)


# ---------------------------------------------------------------------------
# Suite A — dl_hook global state transitions
# ---------------------------------------------------------------------------


class TestDlHook:
    def setup_method(self):
        # Reset global bar before each test
        mdler.current_bar = None

    def test_finished_clears_existing_bar(self):
        mdler.current_bar = MagicMock()
        dl_hook({"status": "finished", "total_bytes": 100, "downloaded_bytes": 100})
        assert mdler.current_bar is None

    def test_finished_when_no_bar_no_crash(self):
        mdler.current_bar = None
        dl_hook({"status": "finished", "total_bytes": 100, "downloaded_bytes": 100})
        assert mdler.current_bar is None

    def test_downloading_creates_bar_when_none(self):
        with patch("music_downloader.music_dler.ProgressBar") as mock_pb:
            mock_bar = MagicMock()
            mock_pb.return_value = mock_bar
            dl_hook({"status": "downloading", "total_bytes": 100, "downloaded_bytes": 50})
        assert mdler.current_bar is mock_bar

    def test_downloading_reuses_existing_bar(self):
        existing_bar = MagicMock()
        mdler.current_bar = existing_bar
        dl_hook({"status": "downloading", "total_bytes": 100, "downloaded_bytes": 75})
        assert mdler.current_bar is existing_bar
        existing_bar.update.assert_called_once_with(75)

    def test_unknown_status_no_side_effects(self):
        mdler.current_bar = None
        dl_hook({"status": "processing"})
        assert mdler.current_bar is None


# ---------------------------------------------------------------------------
# Suite B — FileCleanerPostProcessor.run
# ---------------------------------------------------------------------------


class TestFileCleanerPostProcessor:
    def setup_method(self):
        mdler.CURRENT_PUBLISHER_ALBUM_PATTERNS = []
        mdler.CURRENT_PUBLISHER_TRACK_PATTERNS = []

    def _make_pp(self):
        pp = FileCleanerPostProcessor()
        pp._downloader = MagicMock()
        return pp

    def test_no_filepath_key_returns_early(self):
        pp = self._make_pp()
        info = {"title": "something"}
        result = pp.run(info)
        assert result == ([], info)

    def test_none_filepath_returns_early(self):
        pp = self._make_pp()
        info = {"filepath": None}
        result = pp.run(info)
        assert result == ([], info)

    def test_valid_filepath_calls_tag_folder(self, tmp_path):
        publisher = tmp_path / "MyChannel"
        album_folder = publisher / "20231115 - Album"
        album_folder.mkdir(parents=True)
        filepath = album_folder / "01 - Track.mp3"
        filepath.touch()

        with (
            patch("music_downloader.music_dler.tag_folder") as mock_tag,
            patch("music_downloader.music_dler.crop_edges"),
            patch.object(Path, "glob", return_value=iter([])),
        ):
            pp = self._make_pp()
            pp.run({"filepath": str(filepath)})

        mock_tag.assert_called_once()
        called_folder = mock_tag.call_args[0][0]
        assert called_folder == album_folder

    def test_thumbnail_found_calls_crop_edges(self, tmp_path):
        publisher = tmp_path / "MyChannel"
        album_folder = publisher / "20231115 - Album"
        album_folder.mkdir(parents=True)
        filepath = album_folder / "01 - Track.mp3"
        filepath.touch()
        thumb = album_folder / "_ - thumbnail.jpg"
        thumb.touch()

        with (
            patch("music_downloader.music_dler.tag_folder"),
            patch("music_downloader.music_dler.crop_edges") as mock_crop,
        ):
            pp = self._make_pp()
            pp.run({"filepath": str(filepath)})

        mock_crop.assert_called_once_with(thumb, overwrite=True)

    def test_no_thumbnail_crop_not_called(self, tmp_path):
        publisher = tmp_path / "MyChannel"
        album_folder = publisher / "20231115 - Album"
        album_folder.mkdir(parents=True)
        filepath = album_folder / "01 - Track.mp3"
        filepath.touch()

        with (
            patch("music_downloader.music_dler.tag_folder"),
            patch("music_downloader.music_dler.crop_edges") as mock_crop,
        ):
            pp = self._make_pp()
            pp.run({"filepath": str(filepath)})

        mock_crop.assert_not_called()

    @pytest.mark.xfail(strict=True, reason="Bug #3: short filepath causes ValueError on parts[-2:] unpack")
    def test_short_path_raises_valueerror(self):
        pp = self._make_pp()
        pp.run({"filepath": "song.mp3"})


# ---------------------------------------------------------------------------
# Suite C — download_music option building
# ---------------------------------------------------------------------------


class TestDownloadMusicOptions:
    """Inspect ydl_opts built by download_music without making real downloads."""

    def _capture_opts(self, **kwargs):
        """Call download_music and capture the ydl_opts passed to YoutubeDL."""
        captured = {}

        class FakeYDL:
            def __init__(self, opts):
                captured["opts"] = opts

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

            def add_post_processor(self, pp):
                pass

            def download(self, urls):
                pass

        defaults = dict(name="Chan", url="https://example.com", only_music=False)
        defaults.update(kwargs)

        with (
            patch("music_downloader.music_dler.parse_options", return_value=(None, None, None, {})),
            patch("music_downloader.music_dler.YoutubeDL", FakeYDL),
        ):
            download_music(**defaults)

        return captured["opts"]

    def test_only_music_adds_ffmpeg_extract_audio(self):
        opts = self._capture_opts(only_music=True)
        keys = [pp["key"] for pp in opts["postprocessors"]]
        assert keys[0] == "FFmpegExtractAudio"

    def test_only_music_sets_format(self):
        opts = self._capture_opts(only_music=True)
        assert opts["format"] == "bestaudio/best"

    def test_no_music_no_ffmpeg_extract(self):
        opts = self._capture_opts(only_music=False)
        keys = [pp["key"] for pp in opts["postprocessors"]]
        assert "FFmpegExtractAudio" not in keys

    def test_last_date_sets_daterange(self):
        from datetime import date

        from yt_dlp.utils import DateRange

        opts = self._capture_opts(last_date="2023-01-15")
        assert "daterange" in opts
        assert isinstance(opts["daterange"], DateRange)
        # DateRange.start is a datetime.date parsed from "20230115"
        assert opts["daterange"].start == date(2023, 1, 15)

    def test_no_last_date_no_daterange(self):
        opts = self._capture_opts(last_date=None)
        assert "daterange" not in opts

    def test_album_regexes_compiled_into_global(self):
        self._capture_opts(album_regexes=[r"(?P<album>.*)"])
        assert len(mdler.CURRENT_PUBLISHER_ALBUM_PATTERNS) == 1
        assert hasattr(mdler.CURRENT_PUBLISHER_ALBUM_PATTERNS[0], "match")

    def test_track_regexes_compiled_into_global(self):
        self._capture_opts(track_regexes=[r"(?P<title>.*)"])
        assert len(mdler.CURRENT_PUBLISHER_TRACK_PATTERNS) == 1
        assert hasattr(mdler.CURRENT_PUBLISHER_TRACK_PATTERNS[0], "match")

    @pytest.mark.xfail(strict=True, reason="Bug #5: invalid regex string raises re.error, not caught")
    def test_invalid_album_regex_raises(self):
        self._capture_opts(album_regexes=[r"(?P<bad"])

    @pytest.mark.xfail(strict=True, reason="Bug #5: invalid regex string raises re.error, not caught")
    def test_invalid_track_regex_raises(self):
        self._capture_opts(track_regexes=[r"(unclosed"])

    def test_rejected_video_exception_caught(self):
        from yt_dlp.utils import RejectedVideoReached

        class FakeYDL:
            def __init__(self, opts):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

            def add_post_processor(self, pp):
                pass

            def download(self, urls):
                raise RejectedVideoReached()

        with (
            patch("music_downloader.music_dler.parse_options", return_value=(None, None, None, {})),
            patch("music_downloader.music_dler.YoutubeDL", FakeYDL),
        ):
            # Should not propagate
            download_music(name="Chan", url="https://example.com")

    def test_url_passed_to_download(self):
        download_calls = []

        class FakeYDL:
            def __init__(self, opts):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

            def add_post_processor(self, pp):
                pass

            def download(self, urls):
                download_calls.extend(urls)

        with (
            patch("music_downloader.music_dler.parse_options", return_value=(None, None, None, {})),
            patch("music_downloader.music_dler.YoutubeDL", FakeYDL),
        ):
            download_music(name="Chan", url="https://my-channel.example.com")

        assert download_calls == ["https://my-channel.example.com"]


# ---------------------------------------------------------------------------
# Suite D — global state isolation between calls
# ---------------------------------------------------------------------------


class TestGlobalStateIsolation:
    def _call(self, **kwargs):
        class FakeYDL:
            def __init__(self, opts):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

            def add_post_processor(self, pp):
                pass

            def download(self, urls):
                pass

        defaults = dict(name="Chan", url="https://example.com", only_music=False)
        defaults.update(kwargs)
        with (
            patch("music_downloader.music_dler.parse_options", return_value=(None, None, None, {})),
            patch("music_downloader.music_dler.YoutubeDL", FakeYDL),
        ):
            download_music(**defaults)

    def test_second_call_replaces_globals(self):
        self._call(album_regexes=[r"(?P<album>first)"])
        first_patterns = list(mdler.CURRENT_PUBLISHER_ALBUM_PATTERNS)

        self._call(album_regexes=[r"(?P<album>second)"])
        second_patterns = list(mdler.CURRENT_PUBLISHER_ALBUM_PATTERNS)

        assert len(second_patterns) == 1
        assert second_patterns[0].pattern == r"(?P<album>second)"

    def test_empty_regexes_clears_globals(self):
        self._call(album_regexes=[r"(?P<album>.*)"])
        assert len(mdler.CURRENT_PUBLISHER_ALBUM_PATTERNS) == 1

        self._call(album_regexes=[])
        assert mdler.CURRENT_PUBLISHER_ALBUM_PATTERNS == []


# ---------------------------------------------------------------------------
# Suite E — main() JSON loading and channel loop
# ---------------------------------------------------------------------------


class TestMain:
    def _run_main(self, load_return=None, load_raises=None):
        """Run main() with mocked file I/O."""
        channel = {
            "name": "Chan",
            "url": "https://example.com",
            "only_music": True,
            "last_date": "2023-01-01T00:00:00",
            "album_regexes": [],
            "track_regexes": [],
        }
        channels = load_return if load_return is not None else [channel]

        with (
            patch.object(Path, "mkdir"),
            patch.object(Path, "touch"),
            patch.object(Path, "open", MagicMock()),
            patch("music_downloader.music_dler.json.load", side_effect=json.JSONDecodeError("err", "", 0) if load_raises else lambda f: channels),
            patch("music_downloader.music_dler.json.dump") as mock_dump,
            patch("music_downloader.music_dler.download_music") as mock_dl,
        ):
            mdler.main()

        return mock_dl, mock_dump

    def test_valid_channels_calls_download(self):
        mock_dl, _ = self._run_main()
        assert mock_dl.call_count == 1
        call_kwargs = mock_dl.call_args
        assert call_kwargs[0][0] == "Chan"
        assert call_kwargs[0][1] == "https://example.com"

    def test_json_decode_error_no_crash(self):
        mock_dl, _ = self._run_main(load_raises=True)
        mock_dl.assert_not_called()

    def test_empty_channel_list_no_download(self):
        mock_dl, _ = self._run_main(load_return=[])
        mock_dl.assert_not_called()

    def test_last_date_updated_after_download(self):
        _, mock_dump = self._run_main()
        assert mock_dump.call_count == 1
        saved_channels = mock_dump.call_args[0][0]
        assert "last_date" in saved_channels[0]
        # last_date should now be a fresh ISO timestamp (not the old one)
        assert saved_channels[0]["last_date"] != "2023-01-01T00:00:00"
