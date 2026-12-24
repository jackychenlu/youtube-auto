import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from app.models import const
from app.models.schema import VideoParams
from app.services import fonts, task as tm
from app.services import state as sm
from test.services.fonts import write_test_font


class TestSubtitleFont(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = os.path.join(temp.name, "project")
        self.system = os.path.join(temp.name, "system")
        for directory in (self.project, os.path.join(self.system, "nested")):
            os.makedirs(directory)
        fonts._system_fonts.cache_clear()
        self.addCleanup(fonts._system_fonts.cache_clear)
        for target, value in (
            ("app.services.fonts.utils.font_dir", lambda: self.project),
            (
                "app.services.fonts._system_font_locations",
                lambda: (("First.ttf", "second.ttf"), [self.system, "/does/not/exist"]),
            ),
        ):
            patcher = patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def add(self, *parts):
        """放一个真的字型文件（Pillow 内建的拉丁字型）"""
        path = os.path.join(*parts)
        os.replace(write_test_font(os.path.dirname(path)), path)
        return path

    def test_selected_project_font_wins(self):
        self.add(self.system, "First.ttf")
        self.add(self.project, "a.ttf")
        chosen = self.add(self.project, "b.otf")
        self.assertEqual(fonts.list_project_fonts(), ["a.ttf", "b.otf"])
        self.assertEqual(fonts.resolve_subtitle_font("b.otf", "Hello"), os.path.realpath(chosen))

    def test_selected_font_without_glyphs_is_kept(self):
        """用户自己选的字型缺字时只警告，不擅自换掉"""
        chosen = self.add(self.project, "a.ttf")
        self.assertEqual(fonts.resolve_subtitle_font("a.ttf", "你好"), os.path.realpath(chosen))

    def test_missing_default_font_uses_project_then_system_font(self):
        system = self.add(self.system, "nested", "first.TTF")
        self.assertEqual(fonts.resolve_subtitle_font("STHeitiMedium.ttc", "Hello"), system)
        project = self.add(self.project, "mine.ttf")
        self.assertEqual(fonts.resolve_subtitle_font(None, "Hello"), os.path.realpath(project))

    def test_other_installed_fonts_are_the_last_resort(self):
        self.add(self.system, "Wingdings.ttf")
        self.add(self.system, "Some-Italic.ttf")
        other = self.add(self.system, "Unlisted-Regular.ttf")
        self.assertEqual(fonts.resolve_subtitle_font("", "Hello"), other)
        fonts._system_fonts.cache_clear()
        preferred = self.add(self.system, "second.ttf")
        self.assertEqual(fonts.resolve_subtitle_font("", "Hello"), preferred)

    def test_font_that_can_display_the_script_is_preferred(self):
        self.add(self.system, "First.ttf")
        better = self.add(self.system, "second.ttf")
        with patch(
            "app.services.fonts._missing_characters",
            side_effect=lambda path, _text: 0 if path == better else 2,
        ):
            self.assertEqual(fonts.resolve_subtitle_font("", "你好"), better)

    def test_missing_characters_are_counted(self):
        path = self.add(self.system, "First.ttf")
        self.assertEqual(fonts._missing_characters(path, "Hello, 你好你好！"), 2)
        self.assertEqual(fonts._missing_characters(path, ""), 0)

    def test_broken_font_is_skipped(self):
        Path(self.system, "First.ttf").write_bytes(b"not a font")
        good = self.add(self.system, "second.ttf")
        self.assertEqual(fonts.resolve_subtitle_font("", "Hello"), good)

    def test_font_name_cannot_leave_the_font_directory(self):
        outside = os.path.join(os.path.dirname(self.project), "outside")
        os.makedirs(outside)
        self.add(outside, "other.ttf")
        with self.assertRaises(fonts.FontNotFoundError):
            fonts.resolve_subtitle_font("../outside/other.ttf", "Hello")

    def test_task_stops_before_spending_anything_without_fonts(self):
        params = VideoParams(video_subject="test", font_name="")
        with patch.object(tm.llm, "generate_script") as generate_script:
            self.assertIsNone(tm.start("no-font", params))
        generate_script.assert_not_called()
        self.assertEqual(sm.state.get_task("no-font")["state"], const.TASK_STATE_FAILED)

    def test_tasks_without_subtitles_do_not_need_a_font(self):
        cases = [
            (VideoParams(video_subject="t", subtitle_enabled=False), "video"),
            (VideoParams(video_subject="t", custom_audio_file="a.mp3"), "video"),
            (VideoParams(video_subject="t"), "script"),
        ]
        for params, stop_at in cases:
            with self.subTest(params=params, stop_at=stop_at):
                with patch.object(tm.llm, "generate_script", return_value="") as generate_script:
                    tm.start("no-font", params, stop_at=stop_at)
                generate_script.assert_called_once()


if __name__ == "__main__":
    unittest.main()
