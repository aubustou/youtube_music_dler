"""Tests for music_downloader/tagger.py"""
import re
from pathlib import Path
from unittest.mock import MagicMock, call, patch

import pytest

from music_downloader.tagger import tag_folder, to_tags


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_mp3_mock(mocker):
    """Patch MP3 and return (mock_class, mock_instance)."""
    mock_instance = MagicMock()
    mock_class = mocker.patch("music_downloader.tagger.MP3", return_value=mock_instance)
    return mock_class, mock_instance


def _make_file(folder: Path, name: str) -> Path:
    p = folder / name
    p.touch()
    return p


# ---------------------------------------------------------------------------
# Suite A — Unicode normalization (verified via extracted album)
# ---------------------------------------------------------------------------


class TestUnicodeNormalization:
    """tag_folder normalizes the folder name before regex matching."""

    def _run(self, mocker, folder_name: str, common_album_regexes):
        """Build a two-level path, run tag_folder, return the TALB text."""
        tmp = Path(folder_name).parent if "/" in folder_name else None
        # Build a proper two-level folder
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            parent = Path(d) / "Publisher"
            parent.mkdir()
            folder = parent / folder_name
            folder.mkdir()

            mp3 = folder / "01 - Track.mp3"
            mp3.touch()

            _, mock_instance = _make_mp3_mock(mocker)
            mocker.patch("music_downloader.tagger.Path.read_bytes", return_value=b"")

            tag_folder(folder, common_album_regexes, [
                re.compile(r"(?P<track_number>\d+) - (?P<title>.*)"),
            ])

            # Return the text passed to TALB
            talb_call = mock_instance.__setitem__.call_args_list
            album_arg = next(
                (args[0][1].text[0] for args in talb_call if args[0][0] == "TALB"),
                None,
            )
            return album_arg

    def test_en_dash_replaced(self, mocker, common_album_regexes):
        """En-dash (U+2013) in folder name is replaced with hyphen."""
        album = self._run(mocker, "20231115 - Artist \u2013 My Album", common_album_regexes)
        assert album == "My Album"

    def test_em_dash_replaced(self, mocker, common_album_regexes):
        """Em-dash (U+2014) in folder name is replaced with hyphen."""
        album = self._run(mocker, "20231115 - Artist \u2014 My Album", common_album_regexes)
        assert album == "My Album"

    def test_lrm_stripped(self, mocker, common_album_regexes):
        """Left-to-right mark (U+200E) is removed from folder name."""
        album = self._run(mocker, "20231115 - Artist - My\u200eAlbum", common_album_regexes)
        assert album == "MyAlbum"

    def test_word_joiner_stripped(self, mocker, common_album_regexes):
        """Word joiner (U+2060) is removed from folder name."""
        album = self._run(mocker, "20231115 - Artist - My\u2060Album", common_album_regexes)
        assert album == "MyAlbum"

    def test_mixed_unicode(self, mocker, common_album_regexes):
        """Multiple special chars all normalized together."""
        album = self._run(
            mocker,
            "20231115 - Artist \u2013 My\u200e\u2060Album",
            common_album_regexes,
        )
        assert album == "MyAlbum"


# ---------------------------------------------------------------------------
# Suite B — album_artist_sort prefix rotation
# ---------------------------------------------------------------------------


class TestAlbumArtistSort:
    """to_tags writes correct TSO2 based on PREFIXES rotation."""

    def _run_to_tags(self, mocker, album_artist: str, common_track_regexes):
        _, mock_instance = _make_mp3_mock(mocker)
        mocker.patch("music_downloader.tagger.Path.read_bytes", return_value=b"")

        import tempfile

        with tempfile.TemporaryDirectory() as d:
            mp3 = Path(d) / "01 - Track.mp3"
            mp3.touch()
            to_tags(
                mp3,
                album="Album",
                album_artist=album_artist,
                album_artist_sort=None,  # will be overridden by tag_folder; we test it directly
                release_date="2023",
                cover_path=None,
                publisher="Pub",
                channel_track_regexes=common_track_regexes,
            )
        return mock_instance

    def _sort_from_tag_folder(self, mocker, album_artist: str, common_album_regexes, common_track_regexes):
        """Run tag_folder with a folder whose album_artist matches, capture TSO2."""
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "Publisher" / f"20231115 - {album_artist} - Abbey Road"
            folder.mkdir(parents=True)
            mp3 = folder / "01 - Track.mp3"
            mp3.touch()

            _, mock_instance = _make_mp3_mock(mocker)
            mocker.patch("music_downloader.tagger.Path.read_bytes", return_value=b"")

            tag_folder(folder, common_album_regexes, common_track_regexes)

            tso2_call = next(
                (args[0][1].text[0] for args in mock_instance.__setitem__.call_args_list if args[0][0] == "TSO2"),
                None,
            )
            return tso2_call

    def test_no_prefix(self, mocker, common_album_regexes, common_track_regexes):
        result = self._sort_from_tag_folder(mocker, "Metallica", common_album_regexes, common_track_regexes)
        assert result == "Metallica"

    def test_the_prefix(self, mocker, common_album_regexes, common_track_regexes):
        result = self._sort_from_tag_folder(mocker, "The Beatles", common_album_regexes, common_track_regexes)
        assert result == "Beatles, The"

    def test_le_prefix(self, mocker, common_album_regexes, common_track_regexes):
        result = self._sort_from_tag_folder(mocker, "Le Groupe", common_album_regexes, common_track_regexes)
        assert result == "Groupe, Le"

    def test_l_apostrophe_prefix(self, mocker, common_album_regexes, common_track_regexes):
        result = self._sort_from_tag_folder(mocker, "L'Artiste", common_album_regexes, common_track_regexes)
        assert result == "Artiste, L'"

    def test_die_prefix(self, mocker, common_album_regexes, common_track_regexes):
        result = self._sort_from_tag_folder(mocker, "Die Toten Hosen", common_album_regexes, common_track_regexes)
        assert result == "Toten Hosen, Die"

    def test_las_prefix(self, mocker, common_album_regexes, common_track_regexes):
        result = self._sort_from_tag_folder(mocker, "Las Ketchup", common_album_regexes, common_track_regexes)
        assert result == "Ketchup, Las"

    def test_case_insensitive_match(self, mocker, common_album_regexes, common_track_regexes):
        """Prefix match is case-insensitive but output preserves original casing."""
        result = self._sort_from_tag_folder(mocker, "the beatles", common_album_regexes, common_track_regexes)
        assert result == "beatles, the"


# ---------------------------------------------------------------------------
# Suite C — release_date conversion
# ---------------------------------------------------------------------------


class TestReleaseDateConversion:
    def _get_tyer(self, mocker, folder_name: str, common_album_regexes, common_track_regexes):
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "Publisher" / folder_name
            folder.mkdir(parents=True)
            mp3 = folder / "01 - Track.mp3"
            mp3.touch()

            _, mock_instance = _make_mp3_mock(mocker)
            mocker.patch("music_downloader.tagger.Path.read_bytes", return_value=b"")

            tag_folder(folder, common_album_regexes, common_track_regexes)

            return next(
                (args[0][1].text[0] for args in mock_instance.__setitem__.call_args_list if args[0][0] == "TYER"),
                None,
            )

    def test_8char_date_converted(self, mocker, common_album_regexes, common_track_regexes):
        tyer = self._get_tyer(mocker, "20231115 - Artist - Album", common_album_regexes, common_track_regexes)
        assert tyer == "2023-11-15"

    def test_na_date_unchanged(self, mocker, common_album_regexes, common_track_regexes):
        tyer = self._get_tyer(mocker, "NA - Artist - Album", common_album_regexes, common_track_regexes)
        assert tyer == "NA"

    def test_4char_date_unchanged(self, mocker, common_track_regexes):
        # Second album regex: release_date - album (no artist)
        regexes = [re.compile(r"(?P<release_date>[0-9]{4}) - (?P<album>.*)")]
        tyer = self._get_tyer(mocker, "2023 - Album", regexes, common_track_regexes)
        assert tyer == "2023"


# ---------------------------------------------------------------------------
# Suite D — single-file vs multi-file dispatch
# ---------------------------------------------------------------------------


class TestFileDispatch:
    def test_single_file_calls_mp3_once(self, mocker, fake_folder, common_album_regexes, common_track_regexes):
        _make_file(fake_folder, "01 - Track.mp3")
        mock_class, mock_instance = _make_mp3_mock(mocker)
        mocker.patch.object(Path, "unlink")

        tag_folder(fake_folder, common_album_regexes, common_track_regexes)

        assert mock_class.call_count == 1
        Path.unlink.assert_not_called()

    def test_multi_file_full_deleted(self, mocker, fake_folder, common_album_regexes, common_track_regexes):
        full_file = _make_file(fake_folder, "Full - Abbey Road.mp3")
        track = _make_file(fake_folder, "01 - Come Together.mp3")
        mock_class, _ = _make_mp3_mock(mocker)
        unlink_mock = mocker.patch.object(Path, "unlink")

        tag_folder(fake_folder, common_album_regexes, common_track_regexes)

        # unlink called once (for the Full file)
        assert unlink_mock.call_count == 1
        # MP3 called once (for the non-Full track)
        assert mock_class.call_count == 1

    def test_multi_file_no_full(self, mocker, fake_folder, common_album_regexes, common_track_regexes):
        _make_file(fake_folder, "01 - Track One.mp3")
        _make_file(fake_folder, "02 - Track Two.mp3")
        mock_class, _ = _make_mp3_mock(mocker)
        unlink_mock = mocker.patch.object(Path, "unlink")

        tag_folder(fake_folder, common_album_regexes, common_track_regexes)

        unlink_mock.assert_not_called()
        assert mock_class.call_count == 2

    def test_empty_file_list_no_crash(self, mocker, fake_folder, common_album_regexes, common_track_regexes):
        mock_class, _ = _make_mp3_mock(mocker)

        tag_folder(fake_folder, common_album_regexes, common_track_regexes)

        mock_class.assert_not_called()


# ---------------------------------------------------------------------------
# Suite E — known crash: short folder path (Bug #4)
# ---------------------------------------------------------------------------


class TestShortFolderPath:
    @pytest.mark.xfail(strict=True, reason="Bug #4: folder.parts[-2:] unpacking crashes on short paths")
    def test_single_component_folder_raises(self, common_album_regexes, common_track_regexes):
        tag_folder(Path("album"), common_album_regexes, common_track_regexes)

    @pytest.mark.xfail(strict=True, reason="Bug #4: folder.parts[-2:] unpacking crashes on short paths")
    def test_root_folder_raises(self, common_album_regexes, common_track_regexes):
        tag_folder(Path("/"), common_album_regexes, common_track_regexes)


# ---------------------------------------------------------------------------
# Suite F — to_tags ID3 frame writing
# ---------------------------------------------------------------------------


class TestToTagsFrames:
    def _run(self, mocker, stem: str, cover_path=None, album_artist="Artist", channel_track_regexes=None):
        if channel_track_regexes is None:
            channel_track_regexes = [
                re.compile(r"(?P<track_number>\d+) - (?P<artist>.*) - (?P<title>.*)"),
                re.compile(r"(?P<track_number>\d+) - (?P<title>.*)"),
                re.compile(r"(?P<track_number>Full) - (?P<artist>.*) - (?P<title>.*)"),
                re.compile(r"(?P<track_number>Full) - (?P<title>.*)"),
            ]
        _, mock_instance = _make_mp3_mock(mocker)
        mocker.patch("music_downloader.tagger.Path.read_bytes", return_value=b"fake_jpeg")

        import tempfile

        with tempfile.TemporaryDirectory() as d:
            mp3 = Path(d) / f"{stem}.mp3"
            mp3.touch()
            result = to_tags(
                mp3,
                album="Abbey Road",
                album_artist=album_artist,
                album_artist_sort=f"{album_artist} Sort",
                release_date="2023-01-01",
                cover_path=cover_path,
                publisher="Publisher",
                channel_track_regexes=channel_track_regexes,
            )
        return mock_instance, result

    def test_all_frames_written(self, mocker):
        mock_instance, _ = self._run(mocker, "01 - Artist - Title")
        keys_set = {args[0][0] for args in mock_instance.__setitem__.call_args_list}
        assert {"TALB", "TIT2", "TPE1", "TPE2", "TPUB", "TRCK", "TYER", "TSO2"}.issubset(keys_set)

    def test_apic_written_with_cover(self, mocker, tmp_path):
        cover = tmp_path / "cover.jpg"
        cover.touch()
        mock_instance, _ = self._run(mocker, "01 - Artist - Title", cover_path=cover)
        keys_set = {args[0][0] for args in mock_instance.__setitem__.call_args_list}
        assert "APIC" in keys_set

    def test_apic_not_written_without_cover(self, mocker):
        mock_instance, _ = self._run(mocker, "01 - Artist - Title", cover_path=None)
        keys_set = {args[0][0] for args in mock_instance.__setitem__.call_args_list}
        assert "APIC" not in keys_set

    def test_full_track_number_becomes_1(self, mocker):
        mock_instance, _ = self._run(mocker, "Full - Artist - Title")
        trck_call = next(
            args[0][1].text[0] for args in mock_instance.__setitem__.call_args_list if args[0][0] == "TRCK"
        )
        assert trck_call == "1"

    def test_numeric_track_number_preserved(self, mocker):
        mock_instance, _ = self._run(mocker, "03 - Artist - Title")
        trck_call = next(
            args[0][1].text[0] for args in mock_instance.__setitem__.call_args_list if args[0][0] == "TRCK"
        )
        assert trck_call == "03"

    def test_artist_fallback_to_album_artist(self, mocker):
        """When regex has no 'artist' group, TPE1 falls back to album_artist."""
        regexes = [re.compile(r"(?P<track_number>\d+) - (?P<title>.*)")]
        mock_instance, _ = self._run(mocker, "01 - Title Only", channel_track_regexes=regexes, album_artist="Beatles")
        tpe1_call = next(
            args[0][1].text[0] for args in mock_instance.__setitem__.call_args_list if args[0][0] == "TPE1"
        )
        assert tpe1_call == "Beatles"

    def test_no_regex_match_save_still_called(self, mocker):
        """Even with no matching regex, save() is called (no crash)."""
        mock_instance, _ = self._run(mocker, "unrecognized-stem", channel_track_regexes=[])
        mock_instance.save.assert_called_once()

    def test_returns_regex_index_on_match(self, mocker):
        """to_tags returns the index of the matching regex."""
        _, result = self._run(mocker, "01 - Artist - Title")
        assert result == 0

    def test_returns_second_index_when_first_skipped(self, mocker):
        """Returns index 1 when second regex matches."""
        regexes = [
            re.compile(r"(?P<track_number>\d+) - (?P<artist>.*) - (?P<title>.*)"),
            re.compile(r"(?P<track_number>\d+) - (?P<title>.*)"),
        ]
        _, result = self._run(mocker, "01 - Title Only", channel_track_regexes=regexes)
        assert result == 1


# ---------------------------------------------------------------------------
# Suite G — silent exception swallow characterization (Bug #6)
# ---------------------------------------------------------------------------


class TestDeleteExceptionSwallow:
    def test_delete_exception_silently_ignored(self, mocker):
        """mp3file.delete() exceptions are swallowed; save() still runs."""
        _, mock_instance = _make_mp3_mock(mocker)
        mock_instance.delete.side_effect = Exception("disk full")
        mocker.patch("music_downloader.tagger.Path.read_bytes", return_value=b"")

        import tempfile

        with tempfile.TemporaryDirectory() as d:
            mp3 = Path(d) / "01 - Track.mp3"
            mp3.touch()
            to_tags(
                mp3,
                album="Album",
                album_artist="Artist",
                album_artist_sort="Artist",
                release_date="2023",
                cover_path=None,
                publisher="Pub",
                channel_track_regexes=[re.compile(r"(?P<track_number>\d+) - (?P<title>.*)")],
            )

        mock_instance.save.assert_called_once()
