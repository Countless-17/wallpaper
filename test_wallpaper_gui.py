from __future__ import annotations

import json
import shutil
import tkinter as tk
import unittest
from pathlib import Path
from tkinter import ttk
from types import SimpleNamespace
from unittest import mock
from uuid import uuid4

import wallpaper as wp
import wallpaper_gui as gui
import ai_tags as ai

try:
    from PIL import Image as PILImage
except ImportError:
    PILImage = None


TEST_TMP_ROOT = Path(__file__).resolve().parent / ".test_tmp"


class WallpaperGuiTests(unittest.TestCase):
    def setUp(self) -> None:
        TEST_TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.tmp = TEST_TMP_ROOT / f"gui-test-{uuid4().hex}"
        self.tmp.mkdir()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

        self.wallpaper_dir = self.tmp / "wallpapers"
        self.wallpaper_dir.mkdir()
        (self.wallpaper_dir / "sub").mkdir()
        if PILImage is not None:
            PILImage.new("RGB", (320, 200), (180, 90, 60)).save(
                self.wallpaper_dir / "a.jpg"
            )
            PILImage.new("RGB", (160, 240), (40, 110, 180)).save(
                self.wallpaper_dir / "b.png"
            )
            PILImage.new("RGB", (200, 100), (60, 160, 90)).save(
                self.wallpaper_dir / "sub" / "c.bmp"
            )
        else:
            for name in ("a.jpg", "b.png", "sub/c.bmp"):
                (self.wallpaper_dir / name).write_bytes(b"fake image")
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
        self.auto_now = [0.0]
        self.desktop_hidden = [True]
        self.app = gui.WallpaperApp(
            self.root,
            tool=self.tool,
            auto_clock=lambda: self.auto_now[0],
            desktop_hidden=lambda: self.desktop_hidden[0],
        )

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

    def click_chip(
        self, tree: gui.WallpaperList, chip: dict[str, object], *, on_close: bool = False
    ) -> None:
        top = float(tree.canvasy(0))
        x = float(chip["close_x"] if on_close else chip["x1"]) + 5
        y = (float(chip["y1"]) + float(chip["y2"])) / 2 - top
        tree._on_click(SimpleNamespace(x=x, y=y))

    def test_loads_saved_settings_and_lists_library(self) -> None:
        self.assertEqual(self.root.title(), "轻壁纸 v1.3.0")
        self.assertEqual(self.app.folder_var.get(), str(self.wallpaper_dir.resolve()))
        self.assertEqual(self.app.interval_var.get(), "30m")
        self.assertEqual(
            self.shown_images(), ["a.jpg", "b.png", "sub/c.bmp"]
        )
        self.assertEqual(self.app.tree.set("1", "number"), "1")
        self.assertEqual(self.app.tree.set("1", "image"), "a.jpg")
        self.assertEqual(self.app.tree.set("1", "tags"), "风景、蓝色")
        self.assertEqual(self.app.tree.chips_for("1"), ("风景", "蓝色"))
        self.assertEqual(self.app.tree.chips_for("3"), ("夜景",))
        self.assertEqual(self.app.summary_var.get(), "共 3 张图片")
        self.assertEqual(self.app.auto_status_var.get(), "自动切换未启动")
        self.assertEqual(str(self.app.add_tags_button["state"]), "disabled")
        self.assertEqual(str(self.app.ai_tags_button["state"]), "disabled")
        self.assertFalse(hasattr(self.app, "remove_tags_button"))

        self.app.tree.selection_set("1")
        self.app._on_tree_select(None)
        self.assertEqual(str(self.app.add_tags_button["state"]), "normal")
        self.assertEqual(str(self.app.ai_tags_button["state"]), "normal")
        self.root.update_idletasks()
        self.assertEqual(self.app.tree.yview()[0], 0.0)

    def test_default_window_has_enough_room_for_its_sections(self) -> None:
        self.root.update_idletasks()
        self.assertLessEqual(self.root.winfo_reqwidth(), 960)
        self.assertLessEqual(self.root.winfo_reqheight(), 700)
        self.assertGreaterEqual(self.root.minsize()[1], 700)

    def test_preview_follows_selection_refresh_and_filter(self) -> None:
        if gui.Image is None:
            self.skipTest("当前环境没有安装 Pillow，跳过预览渲染测试")
        self.assertEqual(self.app.preview_caption_var.get(), "未选择图片")
        self.assertTrue(self.app.preview_canvas.find_withtag("preview-placeholder"))
        self.assertFalse(self.app.preview_canvas.find_withtag("preview-image"))

        self.app.tree.selection_set("1")
        self.app._on_tree_select(None)
        self.assertEqual(self.app.preview_caption_var.get(), "a.jpg · 320×200")
        self.assertTrue(self.app.preview_canvas.find_withtag("preview-image"))
        photo = self.app._preview_photo
        self.assertIsNotNone(photo)
        self.assertLessEqual(photo.width(), self.app._preview_width)
        self.assertLessEqual(photo.height(), self.app._preview_height)
        self.assertAlmostEqual(photo.width() / photo.height(), 320 / 200, places=2)

        self.app.tree.selection_set("2")
        self.app._on_tree_select(None)
        self.assertEqual(self.app.preview_caption_var.get(), "b.png · 160×240")
        self.assertLess(self.app._preview_photo.width(), self.app._preview_photo.height())

        # 增删标签、切换和保存设置都会刷新列表，选中的预览不能因此丢失。
        self.app._refresh_view()
        self.assertEqual(self.app.tree.selection(), ("2",))
        self.assertEqual(self.app.preview_caption_var.get(), "b.png · 160×240")
        self.assertTrue(self.app.preview_canvas.find_withtag("preview-image"))

        self.app.filter_var.set("不存在")
        self.app._apply_filter()
        self.assertEqual(self.app.preview_caption_var.get(), "未选择图片")
        self.assertTrue(self.app.preview_canvas.find_withtag("preview-placeholder"))
        self.assertFalse(self.app.preview_canvas.find_withtag("preview-image"))

    def test_preview_handles_broken_image_and_missing_pillow(self) -> None:
        if gui.Image is None:
            self.skipTest("当前环境没有安装 Pillow，跳过预览渲染测试")
        (self.wallpaper_dir / "b.png").write_bytes(b"not an image")
        self.app.tree.selection_set("2")
        self.app._on_tree_select(None)
        self.assertEqual(self.app.preview_caption_var.get(), "b.png · 无法预览")
        self.assertTrue(self.app.preview_canvas.find_withtag("preview-placeholder"))
        self.assertFalse(self.app.preview_canvas.find_withtag("preview-image"))
        texts = " ".join(
            self.app.preview_canvas.itemcget(item, "text")
            for item in self.app.preview_canvas.find_withtag("preview-placeholder")
        )
        self.assertIn("无法读取", texts)

        self.app.tree.selection_set("1")
        self.app._on_tree_select(None)
        self.assertEqual(self.app.preview_caption_var.get(), "a.jpg · 320×200")
        self.assertTrue(self.app.preview_canvas.find_withtag("preview-image"))

        with (
            mock.patch.object(gui, "Image", None),
            mock.patch.object(gui, "ImageOps", None),
            mock.patch.object(gui, "ImageTk", None),
        ):
            self.app._on_tree_select(None)
        texts = " ".join(
            self.app.preview_canvas.itemcget(item, "text")
            for item in self.app.preview_canvas.find_withtag("preview-placeholder")
        )
        self.assertIn("Pillow", texts)

    def test_preview_respects_exif_orientation(self) -> None:
        if gui.Image is None:
            self.skipTest("当前环境没有安装 Pillow，跳过预览渲染测试")
        image = PILImage.new("RGB", (320, 200), (90, 140, 200))
        exif = PILImage.Exif()
        exif[0x0112] = 6  # 向右旋转 90°，显示时应变成 200×320 的竖图。
        image.save(self.wallpaper_dir / "rotated.jpg", exif=exif)
        self.app._refresh_view()
        iid = self.app._iid_by_image["rotated.jpg"]
        self.app.tree.selection_set(iid)
        self.app._on_tree_select(None)
        self.assertEqual(
            self.app.preview_caption_var.get(), "rotated.jpg · 200×320"
        )
        self.assertLess(self.app._preview_photo.width(), self.app._preview_photo.height())
        self.assertEqual(self.app._preview_photo.height(), self.app._preview_height)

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

    def test_add_edit_and_remove_tags_for_selected_image(self) -> None:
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

        self.app._delete_tag_chip("a.jpg", "清爽")
        self.app._delete_tag_chip("a.jpg", "夜景")
        self.assertEqual(
            self.tool.load_tags()["a.jpg"], ["风景", "蓝色", "蓝色 天空"]
        )
        self.assertIn("删除标签", self.app.status_var.get())
        self.assertEqual(self.app.tree.selection(), ("1",))

        self.app._delete_tag_chip("a.jpg", "不存在")
        self.assertEqual(
            self.tool.load_tags()["a.jpg"], ["风景", "蓝色", "蓝色 天空"]
        )
        self.assertIn("没有标签", self.app.status_var.get())

        self.assertTrue(self.app._edit_tag_chip("a.jpg", "风景", "山景"))
        self.assertEqual(
            self.tool.load_tags()["a.jpg"], ["山景", "蓝色", "蓝色 天空"]
        )
        self.assertEqual(self.app.tree.chips_for("1"), ("山景", "蓝色", "蓝色 天空"))
        self.assertIn("改为", self.app.status_var.get())

        with mock.patch.object(gui.messagebox, "showerror") as show_error:
            self.assertFalse(self.app._edit_tag_chip("a.jpg", "蓝色", "山景"))
            self.assertIn("已经有标签", show_error.call_args.args[1])
            self.assertFalse(self.app._edit_tag_chip("a.jpg", "不存在", "冬季"))
            self.assertIn("没有标签", show_error.call_args.args[1])
            self.assertFalse(self.app._edit_tag_chip("a.jpg", "山景", "  "))
            self.assertIn("不能为空", show_error.call_args.args[1])
        self.assertEqual(
            self.tool.load_tags()["a.jpg"], ["山景", "蓝色", "蓝色 天空"]
        )

        self.assertTrue(self.app._edit_tag_chip("a.jpg", "蓝色", " 蓝色 "))
        self.assertIn("没有变化", self.app.status_var.get())
        self.assertEqual(
            self.tool.load_tags()["a.jpg"], ["山景", "蓝色", "蓝色 天空"]
        )

    def test_tag_chip_click_edits_and_deletes_only_that_tag(self) -> None:
        self.root.update_idletasks()
        tree = self.app.tree
        tree.redraw()

        def hit(tag: str) -> dict[str, object]:
            return next(
                item
                for item in tree._chip_hits
                if item["image"] == "a.jpg" and item["tag"] == tag
            )

        chip = hit("蓝色")
        self.click_chip(tree, chip)
        self.assertEqual(tree.selection(), ("1",))
        self.assertIsNotNone(tree._editor)
        entry = tree._editor["entry"]
        entry.delete(0, "end")
        entry.insert(0, "海蓝")
        tree._commit_edit()
        self.assertIsNone(tree._editor)
        self.assertEqual(self.tool.load_tags()["a.jpg"], ["风景", "海蓝"])
        self.assertEqual(tree.chips_for("1"), ("风景", "海蓝"))

        chip = hit("风景")
        self.click_chip(tree, chip, on_close=True)
        self.assertIsNone(tree._editor)
        self.assertEqual(self.tool.load_tags()["a.jpg"], ["海蓝"])
        self.assertEqual(tree.chips_for("1"), ("海蓝",))

    def test_tag_chips_are_locked_while_auto_is_running(self) -> None:
        scheduled, _cancelled = self._install_fake_timer()
        self.app.interval_var.set("1s")
        self.app._start_auto()
        self.root.update_idletasks()
        tree = self.app.tree
        tree.redraw()
        chip = next(
            item
            for item in tree._chip_hits
            if item["image"] == "a.jpg" and item["tag"] == "风景"
        )
        self.click_chip(tree, chip)
        self.assertIsNone(tree._editor)
        self.assertIn("自动切换中，停止后", self.app.status_var.get())
        self.assertEqual(self.tool.load_tags()["a.jpg"], ["风景", "蓝色"])
        self.assertFalse(self.app._edit_tag_chip("a.jpg", "风景", "山景"))
        self.app._delete_tag_chip("a.jpg", "风景")
        self.assertEqual(self.tool.load_tags()["a.jpg"], ["风景", "蓝色"])
        self.app._stop_auto()

    def test_scrolled_tag_click_uses_row_position_and_keeps_scroll(self) -> None:
        for index in range(9):
            name = f"extra-{index:02}.jpg"
            (self.wallpaper_dir / name).write_bytes(b"fake image")
            self.tool.add_tags(name, [f"标签{index}", f"分类{index}"])
        self.root.geometry("900x700+10000+10000")
        self.root.deiconify()
        self.root.update()
        self.app._refresh_view()
        self.root.update_idletasks()

        tree = self.app.tree
        tree.redraw()
        self.root.update_idletasks()
        tree.yview_moveto(0.5)
        self.root.update_idletasks()
        top = float(tree.canvasy(0))
        view_bottom = top + float(tree.winfo_height())
        visible = [
            item
            for item in tree._chip_hits
            if str(item["image"]).startswith("extra-")
            and top <= float(item["y1"])
            and float(item["y2"]) <= view_bottom
        ]
        self.assertTrue(visible)
        target = visible[-1]
        iid = self.app._iid_by_image[str(target["image"])]
        self.assertGreater(int(iid), 5)

        p = self.app._px
        before_view = tree.yview()[0]
        self.click_chip(tree, target)
        self.root.update_idletasks()
        self.assertEqual(tree.selection(), (iid,))
        self.assertIsNotNone(tree._editor)
        self.assertEqual(tree._editor["image"], target["image"])
        self.assertEqual(tree._editor["tag"], target["tag"])
        self.assertEqual(tree.yview()[0], before_view)
        tree._cancel_edit()

        row_y1, row_y2 = tree._row_boxes[iid]
        tree._on_click(
            SimpleNamespace(x=p(30), y=(row_y1 + row_y2) / 2 - top)
        )
        self.root.update_idletasks()
        self.assertEqual(tree.selection(), (iid,))
        self.assertEqual(tree.yview()[0], before_view)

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

        self.auto_now[0] += 1.0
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
            self.auto_now[0] += 1.0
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

    def test_auto_pauses_while_desktop_visible_and_preserves_countdown(self) -> None:
        scheduled, _cancelled = self._install_fake_timer()
        self.app.interval_var.set("3s")
        self.desktop_hidden[0] = False

        def fire(delta: float) -> None:
            self.auto_now[0] += delta
            scheduled[-1][1]()

        self.app._start_auto()
        self.assertTrue(self.app._auto_paused)
        self.assertEqual(scheduled[-1][0], 1000)
        self.assertIn("计时暂停", self.app.auto_status_var.get())
        self.assertIn("当前能看到桌面", self.app.status_var.get())
        self.assertEqual(self.calls, [])

        # 桌面一直可见时，时间流逝不消耗剩余间隔，也不会触发切换。
        fire(10.0)
        self.assertTrue(self.app._auto_paused)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.app._auto_remaining, 3.0)
        self.assertEqual(len(scheduled), 2)

        self.desktop_hidden[0] = True
        fire(1.0)
        self.assertFalse(self.app._auto_paused)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.app._auto_remaining, 3.0)
        self.assertIn("计时继续", self.app.status_var.get())

        fire(1.0)
        self.assertAlmostEqual(self.app._auto_remaining, 2.0)
        fire(1.0)
        self.assertAlmostEqual(self.app._auto_remaining, 1.0)

        # 用户在倒计时中途回到可见桌面：保留剩余 1 秒，不切换。
        self.desktop_hidden[0] = False
        fire(1.0)
        self.assertTrue(self.app._auto_paused)
        self.assertEqual(self.calls, [])
        self.assertAlmostEqual(self.app._auto_remaining, 1.0)
        fire(20.0)
        self.assertEqual(self.calls, [])
        self.assertAlmostEqual(self.app._auto_remaining, 1.0)

        # 再次遮住桌面后从剩余时间继续（恢复时所在的第一次轮询不扣时间）。
        self.desktop_hidden[0] = True
        fire(1.0)
        self.assertFalse(self.app._auto_paused)
        self.assertAlmostEqual(self.app._auto_remaining, 1.0)
        self.assertEqual(self.calls, [])
        fire(0.9)
        self.assertEqual(self.calls, [])
        self.assertEqual(scheduled[-1][0], 100)
        self.assertAlmostEqual(self.app._auto_remaining, 0.1)
        fire(0.1)
        self.assertEqual(self.calls, [self.wallpaper_dir / "a.jpg"])
        self.assertTrue(self.app._auto_running)
        self.assertFalse(self.app._auto_paused)
        self.assertEqual(self.app._auto_remaining, 3.0)
        self.assertEqual(scheduled[-1][0], 1000)

    def test_auto_rechecks_visibility_at_fire_time(self) -> None:
        scheduled, _cancelled = self._install_fake_timer()
        checks = iter([True, True, False])
        self.app._desktop_hidden = lambda: next(checks, False)
        self.app.interval_var.set("1s")

        self.app._start_auto()
        self.assertFalse(self.app._auto_paused)
        self.auto_now[0] += 1.0
        scheduled[0][1]()

        self.assertEqual(self.calls, [])
        self.assertTrue(self.app._auto_running)
        self.assertTrue(self.app._auto_paused)
        self.assertEqual(self.app._auto_remaining, 0.0)
        self.assertIn("计时已暂停", self.app.status_var.get())
        self.assertEqual(len(scheduled), 2)
        self.assertEqual(scheduled[1][0], 1000)

    def test_auto_pauses_when_visibility_probe_fails(self) -> None:
        scheduled, _cancelled = self._install_fake_timer()
        self.app._desktop_hidden = mock.Mock(side_effect=OSError("检测失败"))
        self.app.interval_var.set("1s")

        self.app._start_auto()

        self.assertTrue(self.app._auto_paused)
        self.assertEqual(self.calls, [])
        self.assertEqual(len(scheduled), 1)
        self.assertEqual(scheduled[0][0], 1000)
        self.assertIn("计时暂停", self.app.auto_status_var.get())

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

    def test_ai_suggestion_only_writes_confirmed_and_selected_tags(self) -> None:
        self.app.tree.selection_set("1")
        self.app._on_tree_select(None)
        requests = []

        def fake_opener(request, timeout):
            requests.append(json.loads(request.data.decode("utf-8")))

            class FakeResponse:
                def __enter__(self):
                    return self

                def __exit__(self, *_args):
                    return False

                def read(self):
                    return json.dumps(
                        {"choices": [{"message": {"content": '["雪山", "蓝色", "冬季", "夜景"]'}}]},
                        ensure_ascii=False,
                    ).encode("utf-8")

            return FakeResponse()

        config = ai.AIConfig(
            api_key="sk-test", base_url="https://example.test/v1", timeout=2.0
        )
        self.app._tag_suggester = lambda image, existing: ai.suggest_tags(
            image, existing, config=config, opener=fake_opener
        )
        seen = []

        def confirm(image, suggestions):
            seen.append((image, list(suggestions)))
            return ["雪山", "冬季"]

        self.app._confirm_ai_tags = confirm
        self.app._suggest_tags_for_selection()

        self.assertEqual(seen, [("a.jpg", ["雪山", "冬季", "夜景"])])
        self.assertIn("文件名：a.jpg", requests[0]["messages"][1]["content"])
        self.assertIn("已有标签：风景、蓝色", requests[0]["messages"][1]["content"])
        self.assertEqual(
            self.tool.load_tags()["a.jpg"], ["风景", "蓝色", "雪山", "冬季"]
        )
        self.assertIn("已为 a.jpg 添加 AI 建议标签", self.app.status_var.get())

    def test_ai_suggestion_cancel_keeps_tags_unchanged(self) -> None:
        self.app.tree.selection_set("1")
        self.app._on_tree_select(None)
        self.app._tag_suggester = lambda _image, _existing: ["雪山", "冬季"]
        self.app._confirm_ai_tags = lambda _image, _tags: None

        with mock.patch.object(gui.messagebox, "showerror") as show_error:
            self.app._suggest_tags_for_selection()
            show_error.assert_not_called()

        self.assertEqual(self.tool.load_tags()["a.jpg"], ["风景", "蓝色"])
        self.assertIn("已取消", self.app.status_var.get())
        self.assertIn("未修改标签", self.app.status_var.get())

    def test_ai_suggestion_failure_is_nonfatal(self) -> None:
        self.app.tree.selection_set("1")
        self.app._on_tree_select(None)
        self.app._tag_suggester = mock.Mock(
            side_effect=wp.ToolError("未配置 AI 密钥，请先设置环境变量 WALLPAPER_AI_KEY。")
        )

        with mock.patch.object(gui.messagebox, "showerror") as show_error:
            self.app._suggest_tags_for_selection()
            show_error.assert_called_once()
            self.assertIn("AI 建议暂不可用", show_error.call_args.args[1])
            self.assertIn("WALLPAPER_AI_KEY", show_error.call_args.args[1])
            self.assertEqual(self.tool.load_tags()["a.jpg"], ["风景", "蓝色"])
            # AI 不可用时，本地切换仍然正常。
            self.app._switch_now()
        self.assertEqual(self.calls, [self.wallpaper_dir / "a.jpg"])

    def test_ai_confirmation_dialog_returns_only_checked_suggestions(self) -> None:
        self.app.tree.selection_set("1")
        self.app._on_tree_select(None)
        self.app._tag_suggester = lambda _image, _existing: ["雪山", "冬季"]
        callback_errors = []

        def drive_dialog() -> None:
            dialogs = [
                child
                for child in self.root.winfo_children()
                if isinstance(child, tk.Toplevel)
            ]
            dialog = dialogs[0] if dialogs else None
            try:
                self.assertIsNotNone(dialog)
                widgets = []
                pending = list(dialog.winfo_children())
                while pending:
                    widget = pending.pop()
                    widgets.append(widget)
                    pending.extend(widget.winfo_children())
                checks = {
                    w.cget("text"): w for w in widgets if isinstance(w, ttk.Checkbutton)
                }
                buttons = {
                    w.cget("text"): w for w in widgets if isinstance(w, ttk.Button)
                }
                self.assertEqual(set(checks), {"雪山", "冬季"})
                checks["冬季"].invoke()
                buttons["确认添加"].invoke()
            except Exception as exc:  # 避免对话框卡住测试进程
                callback_errors.append(exc)
            finally:
                if dialog is not None and dialog.winfo_exists():
                    dialog.destroy()

        self.root.after(50, drive_dialog)
        self.app._suggest_tags_for_selection()

        self.assertEqual(callback_errors, [])
        self.assertEqual(self.tool.load_tags()["a.jpg"], ["风景", "蓝色", "雪山"])


if __name__ == "__main__":
    unittest.main()
