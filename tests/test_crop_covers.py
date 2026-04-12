"""Tests for music_downloader/crop_covers.py"""
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

from music_downloader.crop_covers import crop_edges


# ---------------------------------------------------------------------------
# Suite A — known crash bugs
# ---------------------------------------------------------------------------


class TestKnownBugs:
    @pytest.mark.xfail(strict=True, reason="Bug #1: no None guard after cv2.imread(); TypeError on np.nonzero(None)")
    def test_none_image_crashes(self, tmp_path):
        img_path = tmp_path / "test.jpg"
        img_path.touch()
        with patch("cv2.imread", return_value=None):
            crop_edges(img_path)

    @pytest.mark.xfail(strict=True, reason="Bug #2: all-black image yields empty nonzero arrays; ValueError on np.min([])")
    def test_all_black_image_crashes(self, tmp_path):
        img_path = tmp_path / "test.jpg"
        img_path.touch()
        black = np.zeros((100, 100, 3), dtype=np.uint8)
        with patch("cv2.imread", return_value=black), patch("cv2.imwrite"):
            crop_edges(img_path)


# ---------------------------------------------------------------------------
# Suite B — happy path
# ---------------------------------------------------------------------------


class TestHappyPath:
    def _make_test_image(self, rows=(10, 90), cols=(20, 80), size=(100, 100)):
        """Create an image with non-zero pixels only in the given row/col range."""
        img = np.zeros((size[0], size[1], 3), dtype=np.uint8)
        img[rows[0]:rows[1], cols[0]:cols[1]] = 128
        return img

    def test_normal_image_cropped_correctly(self, tmp_path):
        img_path = tmp_path / "cover.jpg"
        img_path.touch()
        img = self._make_test_image(rows=(10, 90), cols=(20, 80))
        written = {}

        def capture_imwrite(path, arr):
            written["path"] = path
            written["arr"] = arr
            return True

        with patch("cv2.imread", return_value=img), patch("cv2.imwrite", side_effect=capture_imwrite):
            crop_edges(img_path)

        # crop is image[min_y:max_y, min_x:max_x] — exclusive slice, so 79x59
        assert written["arr"].shape == (79, 59, 3)

    def test_overwrite_true_uses_original_path(self, tmp_path):
        img_path = tmp_path / "cover.jpg"
        img_path.touch()
        img = self._make_test_image()

        with patch("cv2.imread", return_value=img), patch("cv2.imwrite") as mock_write:
            crop_edges(img_path, overwrite=True)

        mock_write.assert_called_once()
        written_path = mock_write.call_args[0][0]
        assert written_path == str(img_path)

    def test_overwrite_false_uses_cropped_path(self, tmp_path):
        img_path = tmp_path / "cover.jpg"
        img_path.touch()
        img = self._make_test_image()

        with patch("cv2.imread", return_value=img), patch("cv2.imwrite") as mock_write:
            crop_edges(img_path, overwrite=False)

        mock_write.assert_called_once()
        written_path = mock_write.call_args[0][0]
        assert written_path == str(img_path.with_stem("cropped"))

    def test_single_nonzero_pixel(self, tmp_path):
        """Crop with a single non-zero pixel: min==max so slice is empty (off-by-one in production)."""
        img_path = tmp_path / "cover.jpg"
        img_path.touch()
        img = np.zeros((100, 100, 3), dtype=np.uint8)
        img[50, 50] = 128

        with patch("cv2.imread", return_value=img), patch("cv2.imwrite") as mock_write:
            crop_edges(img_path)

        # imwrite is still called even with the degenerate slice
        mock_write.assert_called_once()

    def test_full_image_no_border(self, tmp_path):
        """When all pixels are non-zero, the crop equals the full image."""
        img_path = tmp_path / "cover.jpg"
        img_path.touch()
        img = np.full((50, 50, 3), 128, dtype=np.uint8)

        written = {}

        def capture_imwrite(path, arr):
            written["arr"] = arr
            return True

        with patch("cv2.imread", return_value=img), patch("cv2.imwrite", side_effect=capture_imwrite):
            crop_edges(img_path)

        # min:max slice is exclusive — last row/col is dropped (off-by-one in production code)
        assert written["arr"].shape == (49, 49, 3)
