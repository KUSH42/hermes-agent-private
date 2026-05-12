"""Tests for LIFE-V2-8: thumbnail temp file cleanup on failure.

TMP-1: temp files leaked when urlretrieve fails or ffmpeg returns non-zero.
"""
from __future__ import annotations

import os
import tempfile
from unittest.mock import MagicMock, patch, call


class TestThumbnailCleanup:
    """LIFE-V2-8: thumbnail helpers unlink temp file on failure."""

    def test_extract_video_thumbnail_nonzero_returncode_unlinks(self):
        """LIFE-V2-8: _extract_video_thumbnail unlinks tmp_path when ffmpeg returncode != 0."""
        from hermes_cli.tui.media_player import _extract_video_thumbnail

        unlinked = []
        fake_tmp_path = "/tmp/fake_thumb_1234.jpg"

        def fake_mkstemp(suffix):
            return (99, fake_tmp_path)

        fake_result = MagicMock()
        fake_result.returncode = 1

        with patch("hermes_cli.tui.media_player.shutil.which", return_value="/usr/bin/ffmpeg"), \
             patch("hermes_cli.tui.media_player.tempfile.mkstemp", side_effect=fake_mkstemp), \
             patch("os.close"), \
             patch("hermes_cli.tui.media_player.subprocess.run", return_value=fake_result), \
             patch("os.unlink", side_effect=lambda p: unlinked.append(p)):
            result = _extract_video_thumbnail("/path/to/video.mp4")

        assert result is None
        assert fake_tmp_path in unlinked, (
            "tmp_path must be unlinked when ffmpeg returns non-zero"
        )

    def test_fetch_youtube_thumbnail_urlretrieve_failure_unlinks(self):
        """LIFE-V2-8: _fetch_youtube_thumbnail unlinks tmp_path when urlretrieve raises."""
        from hermes_cli.tui.media_player import _fetch_youtube_thumbnail

        unlinked = []
        fake_tmp_path = "/tmp/fake_yt_thumb_5678.jpg"

        def fake_mkstemp(suffix):
            return (98, fake_tmp_path)

        with patch("hermes_cli.tui.media_player.tempfile.mkstemp", side_effect=fake_mkstemp), \
             patch("os.close"), \
             patch("os.unlink", side_effect=lambda p: unlinked.append(p)), \
             patch("urllib.request.urlretrieve", side_effect=OSError("network error")):
            result = _fetch_youtube_thumbnail("https://www.youtube.com/watch?v=dQw4w9WgXcQ")

        assert result is None
        assert fake_tmp_path in unlinked, (
            "tmp_path must be unlinked when urlretrieve raises"
        )

    def test_extract_video_thumbnail_success_returns_path(self):
        """LIFE-V2-8: _extract_video_thumbnail returns tmp_path on success (returncode=0)."""
        from hermes_cli.tui.media_player import _extract_video_thumbnail

        fake_tmp_path = "/tmp/fake_thumb_ok.jpg"

        def fake_mkstemp(suffix):
            return (97, fake_tmp_path)

        fake_result = MagicMock()
        fake_result.returncode = 0

        with patch("hermes_cli.tui.media_player.shutil.which", return_value="/usr/bin/ffmpeg"), \
             patch("hermes_cli.tui.media_player.tempfile.mkstemp", side_effect=fake_mkstemp), \
             patch("os.close"), \
             patch("hermes_cli.tui.media_player.subprocess.run", return_value=fake_result):
            result = _extract_video_thumbnail("/path/to/video.mp4")

        assert result == fake_tmp_path
