from __future__ import annotations

import shutil
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock
from uuid import uuid4

import wallpaper as wp
import wallpaper_gui as gui


TEST_TMP_ROOT = Path(__file__).resolve().parent / ".test_tmp"


class WallpaperGuiTests(unittest.TestCase):
    def setUp(self) -> None:
        TEST_TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.tmp = TEST_TMP_ROOT / f"gui-test-{uuid4().hex}"
        self.tmp.mkdir()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

        self.wallpaper_dir = self.tmp / "wallpapers"
        self.wallpaper_dir.mkdir()
        (self.wallpaper_dir / "a.jpg").write_bytes(b"fake image")
        (self.wallpaper_dir / "b.png").write_bytes(b"fake image")
        (self.wallpaper_dir / "sub").mkdir()
        (self.wallpaper_dir / "sub" / "c.bmp").write_bytes(b"fake image")
        (self.wallpaper_dir / "notes.txt").write_text("not an image", encoding="utf-8")

        self.calls: list[Path] = []
        self.tool = wp.WallpaperTool(
            home=self.tmp / "data",
            setter=self.calls.append,
            clock=lambda: 1_700_000_000.0,
        )
        self.tool.init_config(str(self.wallpaper_dir), 1800)
        self.tool.add_tags("a.jpg", ["风景", "蓝色"])
        self.tool.add_tags("b.png", ["风景", "夜景"])
        self.tool.add_tags("sub/c.bmp", ["夜景"])

        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"当前环境无法启动 Tkinter：{exc}")
        self.root.withdraw()
        self.addCleanup(self._destroy_root)
        self.app = gui.WallpaperApp(self.root, tool=self.tool)

    def _destroy_root(self) -> None:
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def shown_images(self) -> list[str]:
        return [
            str(self.app.tree.set(iid, "image"))
            for iid in self.app.tree.get_children()
        ]

    def test_loads_saved_settings_and_lists_library(self) -> None:
        self.assertEqual(self.root.title(), "轻壁纸")
        self.assertEqual(self.app.folder_var.get(), str(self.wallpaper_dir.resolve()))
        self.assertEqual(self.app.interval_var.get(), "30m")
        self.assertEqual(
            self.shown_images(), ["a.jpg", "b.png", "sub/c.bmp"]
        )
        self.assertEqual(self.app.tree.set("1", "number"), "1")
        self.assertEqual(self.app.tree.set("1", "image"), "a.jpg")
        self.assertEqual(self.app.tree.set("1", "tags"), "风景、蓝色")
        self.assertEqual(self.app.summary_var.get(), "共 3 张图片")
        self.assertEqual(self.app.auto_status_var.get(), "自动切换未启动")
        self.assertEqual(str(self.app.add_tags_button["state"]), "disabled")
        self.assertEqual(str(self.app.remove_tags_button["state"]), "disabled")

        self.app.tree.selection_set("1")
        self.app._on_tree_select(None)
        self.assertEqual(str(self.app.add_tags_button["state"]), "normal")
        self.assertEqual(str(self.app.remove_tags_button["state"]), "normal")

    def test_default_window_has_enough_room_for_its_sections(self) -> None:
        self.root.update_idletasks()
        self.assertLessEqual(self.root.winfo_reqwidth(), 960)
        self.assertLessEqual(self.root.winfo_reqheight(), 700)
        self.assertGreaterEqual(self.root.minsize()[1], 700)

    def test_dpi_scale_helpers(self) -> None:
        self.assertEqual(gui.dpi_scale_for(96), 1.0)
        self.assertAlmostEqual(gui.dpi_scale_for(120), 1.25)
        self.assertAlmostEqual(gui.dpi_scale_for(144), 1.5)
        self.assertEqual(gui.dpi_scale_for(0), 1.0)
        self.assertEqual(gui.dpi_scale_for(float("nan")), 1.0)
        self.assertEqual(gui.dpi_scale_for(1000), gui.MAX_UI_SCALE)
        self.assertEqual(gui.scaled_pixels(27, 1.5), 40)
        self.assertEqual(gui.scaled_pixels(1, 1.25), 1)
        self.assertEqual(gui.scaled_pixels(0, 2.0), 0)
        with mock.patch.object(gui.sys, "platform", "linux"):
            self.assertFalse(gui.enable_windows_dpi_awareness())

    def test_filter_all_any_clear_and_original_numbers(self) -> None:
        self.app.filter_var.set("风景 夜景")
        self.app.match_var.set(gui.MATCH_LABELS["all"])
        self.app._apply_filter()
        self.assertEqual(self.shown_images(), ["b.png"])
        self.assertEqual(self.app.tree.get_children(), ("2",))
        self.assertEqual(self.app.summary_var.get(), "筛选命中 1 / 3 张")
        self.assertIn("筛选已应用", self.app.status_var.get())

        self.app.match_var.set(gui.MATCH_LABELS["any"])
        self.app._apply_filter()
        self.assertEqual(self.shown_images(), ["a.jpg", "b.png", "sub/c.bmp"])
        self.assertEqual(self.app.tree.get_children(), ("1", "2", "3"))
        self.assertEqual(self.app.summary_var.get(), "筛选命中 3 / 3 张")

        self.app.filter_var.set("不存在")
        self.app._apply_filter()
        self.assertEqual(self.shown_images(), [])
        self.assertEqual(self.app.summary_var.get(), "筛选命中 0 / 3 张")
        self.assertIn("没有符合", self.app.hint_var.get())
        self.assertEqual(str(self.app.add_tags_button["state"]), "disabled")

        self.app._clear_filter()
        self.assertEqual(self.shown_images(), ["a.jpg", "b.png", "sub/c.bmp"])
        self.assertEqual(self.app.filter_var.get(), "")
        self.assertEqual(self.app.match_var.get(), gui.MATCH_LABELS["all"])
        self.assertEqual(self.app.summary_var.get(), "共 3 张图片")

    def test_parse_tag_input_separators_and_quotes(self) -> None:
        self.assertEqual(
            gui.parse_tag_input('风景, 夜景、清爽  "蓝色 天空"'),
            ["风景", "夜景", "清爽", "蓝色 天空"],
        )
        self.assertEqual(gui.parse_tag_input("  ,，、 "), [])
        with self.assertRaisesRegex(wp.ToolError, "引号"):
            gui.parse_tag_input('"没有闭合')

    def test_add_and_remove_tags_for_selected_image(self) -> None:
        self.app.tree.selection_set("1")
        self.app._on_tree_select(None)

        self.app.tag_var.set("清爽, 夜景")
        self.app._add_tags_to_selection()
        self.assertEqual(
            self.tool.load_tags()["a.jpg"], ["风景", "蓝色", "清爽", "夜景"]
        )
        self.assertEqual(self.app.tree.set("1", "tags"), "风景、蓝色、清爽、夜景")
        self.assertIn("添加标签", self.app.status_var.get())
        self.assertEqual(self.app.tag_var.get(), "")

        self.app.tag_var.set('"蓝色 天空"')
        self.app._add_tags_to_selection()
        self.assertIn("蓝色 天空", self.tool.load_tags()["a.jpg"])

        self.app.tag_var.set("清爽、夜景")
        self.app._remove_tags_from_selection()
        self.assertEqual(
            self.tool.load_tags()["a.jpg"], ["风景", "蓝色", "蓝色 天空"]
        )
        self.assertIn("删除标签", self.app.status_var.get())
        self.assertEqual(self.app.tree.selection(), ("1",))

        self.app.tag_var.set("不存在")
        self.app._remove_tags_from_selection()
        self.assertEqual(
            self.tool.load_tags()["a.jpg"], ["风景", "蓝色", "蓝色 天空"]
        )
        self.assertIn("没有这些标签", self.app.status_var.get())

        self.app.tag_var.set("蓝色 蓝色")
        self.app._remove_tags_from_selection()
        self.assertNotIn("蓝色", self.tool.load_tags()["a.jpg"])
        self.assertIn("蓝色 天空", self.tool.load_tags()["a.jpg"])

    def test_choose_folder_cancel_keeps_data_and_confirm_clears_data(self) -> None:
        other = self.tmp / "other"
        other.mkdir()
        (other / "x.jpg").write_bytes(b"fake image")
        self.tool.switch_once()
        self.app.filter_var.set("夜景")
        self.app._apply_filter()

        with (
            mock.patch.object(
                gui.filedialog, "askdirectory", return_value=str(other)
            ),
            mock.patch.object(gui.messagebox, "askyesno", return_value=False) as ask,
        ):
            self.app._choose_folder()
        ask.assert_called_once()
        self.assertEqual(
            self.tool.load_config().wallpaper_dir,
            self.wallpaper_dir.resolve(),
        )
        self.assertEqual(self.tool.load_tags()["a.jpg"], ["风景", "蓝色"])
        self.assertEqual(self.tool.load_state()["last_wallpaper"], "a.jpg")
        self.assertEqual(self.app.folder_var.get(), str(self.wallpaper_dir.resolve()))

        with (
            mock.patch.object(
                gui.filedialog, "askdirectory", return_value=str(other)
            ),
            mock.patch.object(gui.messagebox, "askyesno", return_value=True) as ask,
        ):
            self.app._choose_folder()
        ask.assert_called_once()
        config = self.tool.load_config()
        self.assertEqual(config.wallpaper_dir, other.resolve())
        self.assertEqual(config.interval_seconds, 1800)
        self.assertEqual(self.tool.load_tags(), {})
        self.assertIsNone(self.tool.load_state()["last_wallpaper"])
        self.assertEqual(self.app.folder_var.get(), str(other.resolve()))
        self.assertEqual(self.shown_images(), ["x.jpg"])
        self.assertEqual(self.app.summary_var.get(), "共 1 张图片")
        self.assertEqual(self.app.filter_var.get(), "")
        self.assertEqual(self.app.match_var.get(), gui.MATCH_LABELS["all"])
        self.assertEqual(self.app._filter_tags, [])
        self.assertIn("共 1 张图片", self.app.status_var.get())

    def test_choosing_same_folder_does_not_ask_or_clear_data(self) -> None:
        with (
            mock.patch.object(
                gui.filedialog,
                "askdirectory",
                return_value=str(self.wallpaper_dir),
            ),
            mock.patch.object(gui.messagebox, "askyesno") as ask,
        ):
            self.app._choose_folder()
        ask.assert_not_called()
        self.assertEqual(self.tool.load_tags()["a.jpg"], ["风景", "蓝色"])
        self.assertEqual(len(self.shown_images()), 3)

    def _install_fake_timer(self) -> tuple[list[tuple[int, object]], list[str]]:
        scheduled: list[tuple[int, object]] = []
        cancelled: list[str] = []

        def fake_after(delay: int, callback: object) -> str:
            scheduled.append((delay, callback))
            return f"timer-{len(scheduled)}"

        def fake_after_cancel(timer_id: str) -> None:
            cancelled.append(timer_id)

        self.root.after = fake_after
        self.root.after_cancel = fake_after_cancel
        return scheduled, cancelled

    def test_start_auto_tick_failure_retry_and_stop(self) -> None:
        scheduled, cancelled = self._install_fake_timer()
        self.app.interval_var.set("1s")
        self.app.filter_var.set("夜景")
        self.app.match_var.set(gui.MATCH_LABELS["any"])
        self.app._apply_filter()

        self.app._start_auto()
        self.assertTrue(self.app._auto_running)
        self.assertEqual(self.tool.load_config().interval_seconds, 1)
        self.assertEqual(self.app.interval_var.get(), "1s")
        self.assertEqual(scheduled[0][0], 1000)
        self.assertEqual(str(self.app.start_button["state"]), "disabled")
        self.assertEqual(str(self.app.stop_button["state"]), "normal")
        self.assertEqual(str(self.app.filter_entry["state"]), "disabled")
        self.assertEqual(str(self.app.match_box["state"]), "disabled")
        self.assertEqual(str(self.app.switch_button["state"]), "disabled")
        self.assertEqual(str(self.app.tag_entry["state"]), "disabled")
        self.assertEqual(self.app._auto_tags, ["夜景"])
        self.assertEqual(self.app._auto_match, "any")
        self.assertIn("自动切换中", self.app.auto_status_var.get())

        scheduled[0][1]()
        self.assertEqual(self.calls, [self.wallpaper_dir / "b.png"])
        self.assertEqual(self.tool.load_state()["last_wallpaper"], "b.png")
        self.assertIn("已切换壁纸：b.png", self.app.status_var.get())
        self.assertTrue(self.app._auto_running)
        self.assertEqual(len(scheduled), 2)
        self.assertEqual(scheduled[1][0], 1000)
        self.assertIn("b.png", self.shown_images())

        with mock.patch.object(gui.messagebox, "showerror") as show_error:
            self.tool._setter = mock.Mock(side_effect=wp.ToolError("模拟坏图"))
            scheduled[1][1]()
            show_error.assert_not_called()
        self.assertTrue(self.app._auto_running)
        self.assertEqual(len(scheduled), 3)
        self.assertIn("下个周期重试", self.app.status_var.get())

        self.app._stop_auto()
        self.assertFalse(self.app._auto_running)
        self.assertEqual(cancelled, ["timer-3"])
        self.assertEqual(self.app.auto_status_var.get(), "自动切换未启动")
        self.assertEqual(str(self.app.start_button["state"]), "normal")
        self.assertEqual(str(self.app.stop_button["state"]), "disabled")
        self.assertEqual(str(self.app.filter_entry["state"]), "normal")
        self.assertEqual(str(self.app.match_box["state"]), "readonly")
        self.assertEqual(str(self.app.switch_button["state"]), "normal")
        self.assertIn("已停止", self.app.status_var.get())

    def test_start_auto_rejects_bad_interval_and_empty_filter(self) -> None:
        scheduled, _cancelled = self._install_fake_timer()
        with mock.patch.object(gui.messagebox, "showerror") as show_error:
            self.app.filter_var.set("不存在")
            self.app._apply_filter()
            self.app._start_auto()
            self.assertFalse(self.app._auto_running)
            self.assertIn("当前标签筛选下没有壁纸", show_error.call_args.args[1])
            self.assertEqual(scheduled, [])

            self.app._clear_filter()
            self.app.interval_var.set("0m")
            self.app._start_auto()
            self.assertFalse(self.app._auto_running)
            self.assertIn("大于 0", show_error.call_args.args[1])
            self.assertEqual(scheduled, [])
            self.assertFalse(self.app._saved_config is None)

        self.app.interval_var.set("2h")
        with mock.patch.object(gui.messagebox, "showerror") as show_error:
            self.app._save_interval()
            show_error.assert_not_called()
        self.assertEqual(self.tool.load_config().interval_seconds, 7200)
        self.assertEqual(self.app.interval_var.get(), "2h")
        self.assertEqual(self.tool.load_tags()["a.jpg"], ["风景", "蓝色"])

    def test_manual_switch_uses_applied_filter_and_reports_failure(self) -> None:
        self.app.filter_var.set("风景")
        self.app._apply_filter()
        self.app._switch_now()
        self.assertEqual(self.calls, [self.wallpaper_dir / "a.jpg"])
        self.assertIn("已切换壁纸：a.jpg", self.app.status_var.get())

        self.tool._setter = mock.Mock(side_effect=wp.ToolError("模拟失败"))
        with mock.patch.object(gui.messagebox, "showerror") as show_error:
            self.app._switch_now()
            show_error.assert_called_once()
            self.assertIn("模拟失败", show_error.call_args.args[1])
        self.assertEqual(self.tool.load_state()["last_wallpaper"], "a.jpg")


if __name__ == "__main__":
    unittest.main()
