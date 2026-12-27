from __future__ import annotations

import io
import json
import os
import shutil
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest import mock
from uuid import uuid4

import wallpaper as wp


TEST_TMP_ROOT = Path(__file__).resolve().parent / ".test_tmp"


class WallpaperToolTests(unittest.TestCase):
    def setUp(self) -> None:
        # 直接在项目内创建独立目录。部分受限环境里 tempfile 新建的目录
        # 无法再创建子目录，而普通 mkdir 工作正常。
        TEST_TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.tmp = TEST_TMP_ROOT / f"test-{uuid4().hex}"
        self.tmp.mkdir()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = self.tmp / "wallpapers"
        self.root.mkdir()
        (self.root / "a.jpg").write_bytes(b"fake image")
        (self.root / "sub").mkdir()
        (self.root / "sub" / "b.PNG").write_bytes(b"fake image")
        (self.root / "notes.txt").write_text("not an image", encoding="utf-8")

        self.home = self.tmp / "data"
        # Windows 的 datetime.fromtimestamp 不接受过小的 Unix 时间戳。
        self.now = [1_700_000_000.0]
        self.calls: list[Path] = []

        def fake_setter(path: Path) -> None:
            self.calls.append(path)

        self.tool = wp.WallpaperTool(
            home=self.home,
            setter=fake_setter,
            clock=lambda: self.now[0],
        )
        self.tool.init_config(str(self.root), 60)

    def run_cli(self, *argv: str) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = wp.main(list(argv), tool=self.tool)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_parse_and_format_duration(self) -> None:
        self.assertEqual(wp.parse_duration("30s"), 30)
        self.assertEqual(wp.parse_duration("30m"), 1800)
        self.assertEqual(wp.parse_duration(" 2h "), 7200)
        for invalid in ("", "30", "0m", "-5m", "1.5h", "1d", "h"):
            with self.subTest(invalid=invalid), self.assertRaises(wp.ToolError):
                wp.parse_duration(invalid)
        self.assertEqual(wp.format_duration(90), "90 秒")
        self.assertEqual(wp.format_duration(1800), "30 分钟")
        self.assertEqual(wp.format_duration(7200), "2 小时")

    def test_init_validates_directory_and_requires_force_to_replace(self) -> None:
        home = self.tmp / "another-data"
        tool = wp.WallpaperTool(home=home, setter=lambda _path: None)
        with self.assertRaisesRegex(wp.ToolError, "不存在"):
            tool.init_config(str(self.tmp / "missing"), 60)

        tool.init_config(str(self.root), 60)
        with self.assertRaisesRegex(wp.ToolError, "--force"):
            tool.init_config(str(self.root), 120)

        other = self.tmp / "other wallpapers"
        other.mkdir()
        (other / "x.bmp").write_bytes(b"fake")
        root, count = tool.init_config(str(other), 120, force=True)
        self.assertEqual(root, other.resolve())
        self.assertEqual(count, 1)
        self.assertEqual(tool.load_config(), wp.Config(other.resolve(), 120))

    def test_init_force_keeps_data_for_same_folder_and_clears_data_for_new_folder(self) -> None:
        self.tool.add_tags("a.jpg", ["风景"])
        self.tool.switch_once()

        self.tool.init_config(str(self.root), 120, force=True)
        self.assertEqual(self.tool.load_tags(), {"a.jpg": ["风景"]})
        self.assertEqual(self.tool.load_state()["last_wallpaper"], "a.jpg")

        other = self.tmp / "other"
        other.mkdir()
        (other / "x.bmp").write_bytes(b"fake")
        self.tool.init_config(str(other), 60, force=True)
        self.assertEqual(self.tool.load_tags(), {})
        self.assertIsNone(self.tool.load_state()["last_wallpaper"])

    def test_init_clears_orphaned_tags_and_state_when_config_is_missing(self) -> None:
        self.tool.add_tags("a.jpg", ["风景"])
        self.tool.switch_once()
        self.tool.config_path.unlink()
        self.tool.init_config(str(self.root), 120)
        self.assertEqual(self.tool.load_tags(), {})
        self.assertIsNone(self.tool.load_state()["last_wallpaper"])

    def test_scan_is_recursive_sorted_and_filters_extensions(self) -> None:
        (self.root / "Z.JPEG").write_bytes(b"fake")
        self.assertEqual(
            wp.scan_wallpapers(self.root),
            ["a.jpg", "sub/b.PNG", "Z.JPEG"],
        )
        empty = self.tmp / "empty"
        empty.mkdir()
        self.assertEqual(wp.scan_wallpapers(empty), [])
        with self.assertRaisesRegex(wp.ToolError, "不是文件夹"):
            wp.scan_wallpapers(self.root / "a.jpg")

    def test_add_tags_deduplicates_trims_and_persists(self) -> None:
        image, added, skipped = self.tool.add_tags("1", ["风景", "风景", " 清爽 "])
        self.assertEqual((image, added, skipped), ("a.jpg", ["风景", "清爽"], []))

        image, added, skipped = self.tool.add_tags("a.jpg", ["清爽", "夜景"])
        self.assertEqual((image, added, skipped), ("a.jpg", ["夜景"], ["清爽"]))

        image, added, _skipped = self.tool.add_tags("sub/b.PNG", ["暗色"])
        self.assertEqual((image, added), ("sub/b.PNG", ["暗色"]))

        stored = json.loads(self.tool.tags_path.read_text(encoding="utf-8"))
        self.assertEqual(
            stored,
            {"a.jpg": ["风景", "清爽", "夜景"], "sub/b.PNG": ["暗色"]},
        )

        reloaded = wp.WallpaperTool(home=self.home, setter=lambda _path: None)
        self.assertEqual(reloaded.load_tags(), stored)

    def test_remove_tags_keeps_remaining_tags_and_removes_empty_entry(self) -> None:
        self.tool.add_tags("a.jpg", ["风景", "清爽", "夜景"])
        image, removed, missing = self.tool.remove_tags("a.jpg", ["风景", "不存在"])
        self.assertEqual((image, removed, missing), ("a.jpg", ["风景"], ["不存在"]))
        self.assertEqual(self.tool.load_tags()["a.jpg"], ["清爽", "夜景"])

        _image, removed, missing = self.tool.remove_tags("a.jpg", ["夜景", "清爽", "夜景"])
        self.assertEqual(removed, ["夜景", "清爽"])
        # 重复写出的标签去重后只删除一次，不会误报为“本来就没有”。
        self.assertEqual(missing, [])
        self.assertNotIn("a.jpg", self.tool.load_tags())
        self.assertTrue(self.tool.tags_path.exists())

        _image, removed, missing = self.tool.remove_tags("a.jpg", ["不存在"])
        self.assertEqual((removed, missing), ([], ["不存在"]))

    def test_edit_tag_keeps_order_and_rejects_conflicts(self) -> None:
        self.tool.add_tags("a.jpg", ["风景", "清爽", "夜景"])
        image, old_tag, new_tag = self.tool.edit_tag("a.jpg", "清爽", " 蓝色 ")
        self.assertEqual((image, old_tag, new_tag), ("a.jpg", "清爽", "蓝色"))
        self.assertEqual(
            self.tool.load_tags()["a.jpg"], ["风景", "蓝色", "夜景"]
        )

        # 同名编辑是幂等的（只去掉两端空白），不会重复写入。
        self.assertEqual(
            self.tool.edit_tag("a.jpg", "蓝色", " 蓝色 "),
            ("a.jpg", "蓝色", "蓝色"),
        )
        self.assertEqual(
            self.tool.load_tags()["a.jpg"], ["风景", "蓝色", "夜景"]
        )

        with self.assertRaisesRegex(wp.ToolError, "已经有标签"):
            self.tool.edit_tag("a.jpg", "风景", "蓝色")
        with self.assertRaisesRegex(wp.ToolError, "没有标签"):
            self.tool.edit_tag("a.jpg", "不存在", "冬季")
        with self.assertRaisesRegex(wp.ToolError, "不能为空"):
            self.tool.edit_tag("a.jpg", "风景", "  ")
        with self.assertRaisesRegex(wp.ToolError, "逗号"):
            self.tool.edit_tag("a.jpg", "风景", "风,景")
        self.assertEqual(
            self.tool.load_tags()["a.jpg"], ["风景", "蓝色", "夜景"]
        )
        # 删除其他标签后，改名后的标签仍可正常编辑。
        self.tool.remove_tags("a.jpg", ["夜景"])
        self.tool.edit_tag("a.jpg", "蓝色", "湖水蓝")
        self.assertEqual(self.tool.load_tags()["a.jpg"], ["风景", "湖水蓝"])

    def test_tag_validation_and_image_reference_errors(self) -> None:
        with self.assertRaisesRegex(wp.ToolError, "不能为空"):
            self.tool.add_tags("1", ["   "])
        with self.assertRaisesRegex(wp.ToolError, "逗号"):
            self.tool.add_tags("1", ["风景,夜景"])
        with self.assertRaisesRegex(wp.ToolError, "编号 99 不存在"):
            self.tool.add_tags("99", ["风景"])
        with self.assertRaisesRegex(wp.ToolError, "不在壁纸目录内"):
            self.tool.add_tags(str(self.root / ".." / "outside.jpg"), ["风景"])
        with self.assertRaisesRegex(wp.ToolError, "支持的格式"):
            self.tool.add_tags("notes.txt", ["风景"])
        with self.assertRaisesRegex(wp.ToolError, "编号 0 不存在"):
            self.tool.remove_tags("0", ["风景"])

    def test_uninitialized_tool_has_actionable_error(self) -> None:
        tool = wp.WallpaperTool(home=self.tmp / "never-initialized", setter=lambda _path: None)
        with self.assertRaisesRegex(wp.ToolError, "尚未初始化"):
            tool.load_config()
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = wp.main(["list"], tool=tool)
        self.assertEqual(code, 1)
        self.assertIn("尚未初始化", stderr.getvalue())

    def test_filter_all_any_and_no_tag_constraint(self) -> None:
        all_wallpapers = ["a.jpg", "sub/b.PNG"]
        tags = {"a.jpg": ["风景", "夜景"], "sub/b.PNG": ["风景", "暗色"]}
        self.assertEqual(
            wp.filter_wallpapers(all_wallpapers, tags, ["风景", "夜景"], "all"),
            ["a.jpg"],
        )
        self.assertEqual(
            wp.filter_wallpapers(all_wallpapers, tags, ["夜景", "暗色"], "all"),
            [],
        )
        self.assertEqual(
            wp.filter_wallpapers(all_wallpapers, tags, ["夜景", "暗色"], "any"),
            ["a.jpg", "sub/b.PNG"],
        )
        self.assertEqual(wp.filter_wallpapers(all_wallpapers, tags, [], "all"), all_wallpapers)
        with self.assertRaises(wp.ToolError):
            wp.filter_wallpapers(all_wallpapers, tags, ["风景"], "xor")

    def test_listing_filter_preserves_original_numbers(self) -> None:
        self.tool.add_tags("a.jpg", ["风景"])
        self.tool.add_tags("sub/b.PNG", ["暗色"])
        entries, total = self.tool.list_wallpapers(["暗色"])
        self.assertEqual(entries, [(2, "sub/b.PNG", ["暗色"])])
        self.assertEqual(total, 2)

        entries, total = self.tool.list_wallpapers(["风景"])
        self.assertEqual(entries, [(1, "a.jpg", ["风景"])])
        self.assertEqual(total, 2)

        entries, total = self.tool.list_wallpapers(["不存在"])
        self.assertEqual((entries, total), ([], 2))

    def test_choose_next_round_robin_and_reset_when_last_is_missing(self) -> None:
        images = ["a.jpg", "sub/b.PNG", "z.png"]
        self.assertIsNone(wp.choose_next([], "a.jpg"))
        self.assertEqual(wp.choose_next(images, None), "a.jpg")
        self.assertEqual(wp.choose_next(images, "a.jpg"), "sub/b.PNG")
        self.assertEqual(wp.choose_next(images, "z.png"), "a.jpg")
        self.assertEqual(wp.choose_next(images, "deleted.jpg"), "a.jpg")
        self.assertEqual(wp.choose_next(["only.png"], "only.png"), "only.png")

    def test_switch_rotates_filtered_wallpapers_and_saves_state(self) -> None:
        (self.root / "c.jpeg").write_bytes(b"fake image")
        self.tool.add_tags("a.jpg", ["风景"])
        self.tool.add_tags("c.jpeg", ["风景"])
        self.tool.add_tags("sub/b.PNG", ["暗色"])

        first = self.tool.switch_once(["风景"])
        self.now[0] = 1_700_000_001.0
        second = self.tool.switch_once(["风景"])
        third = self.tool.switch_once(["暗色"])
        fourth = self.tool.switch_once()

        self.assertEqual(first.wallpaper, "a.jpg")
        self.assertEqual(second.wallpaper, "c.jpeg")
        self.assertEqual(third.wallpaper, "sub/b.PNG")
        self.assertEqual(fourth.wallpaper, "a.jpg")
        self.assertEqual(first.eligible_count, 2)
        self.assertEqual(fourth.total_count, 3)
        self.assertEqual(
            [path.relative_to(self.root).as_posix() for path in self.calls],
            ["a.jpg", "c.jpeg", "sub/b.PNG", "a.jpg"],
        )
        state = self.tool.load_state()
        self.assertEqual(state["last_wallpaper"], "a.jpg")
        self.assertEqual(
            state["last_switched_at"],
            datetime.fromtimestamp(1_700_000_001.0).astimezone().isoformat(timespec="seconds"),
        )

    def test_switch_skips_broken_image_and_keeps_state_if_all_fail(self) -> None:
        def sometimes_fails(path: Path) -> None:
            self.calls.append(path)
            if path.name == "b.PNG":
                raise wp.ToolError("坏图")

        self.tool._setter = sometimes_fails
        first = self.tool.switch_once()
        self.assertEqual(first.wallpaper, "a.jpg")
        second = self.tool.switch_once()
        self.assertEqual(second.wallpaper, "a.jpg")
        self.assertEqual(len(second.skipped), 1)
        self.assertIn("sub/b.PNG", second.skipped[0])
        self.assertEqual([path.name for path in self.calls], ["a.jpg", "b.PNG", "a.jpg"])

        state_before = self.tool.state_path.read_text(encoding="utf-8")

        def always_fails(_path: Path) -> None:
            raise OSError("磁盘或图片有问题")

        self.tool._setter = always_fails
        with self.assertRaisesRegex(wp.ToolError, "保留原壁纸"):
            self.tool.switch_once()
        self.assertEqual(self.tool.state_path.read_text(encoding="utf-8"), state_before)

    def test_switch_empty_or_unmatched_has_clear_error(self) -> None:
        with self.assertRaisesRegex(wp.ToolError, "没有符合筛选条件"):
            self.tool.switch_once(["不存在"])

        empty_root = self.tmp / "empty"
        empty_root.mkdir()
        empty_tool = wp.WallpaperTool(home=self.tmp / "empty-data", setter=lambda _path: None)
        empty_tool.init_config(str(empty_root), 60)
        with self.assertRaisesRegex(wp.ToolError, "没有找到支持的图片"):
            empty_tool.switch_once()

    def test_apply_wallpaper_uses_windows_api_and_reports_failures(self) -> None:
        calls: list[tuple[object, ...]] = []

        class FakeUser32:
            def __init__(self, result: int) -> None:
                def setter(*args: object) -> int:
                    calls.append(args)
                    return result

                # ctypes 函数对象允许赋 argtypes/restype，普通函数对象也可以。
                self.SystemParametersInfoW = setter

        def fake_win_dll(_name: str, *, use_last_error: bool) -> FakeUser32:
            self.assertTrue(use_last_error)
            return FakeUser32(1)

        with (
            mock.patch.object(wp.os, "name", "nt"),
            mock.patch.object(wp.ctypes, "WinDLL", fake_win_dll, create=True),
        ):
            wp.apply_wallpaper(self.root / "a.jpg")
        self.assertEqual(
            calls,
            [(wp.SPI_SETDESKWALLPAPER, 0, str((self.root / "a.jpg").resolve()), 1 | 2)],
        )

        with (
            mock.patch.object(wp.os, "name", "nt"),
            mock.patch.object(wp.ctypes, "WinDLL", lambda *_a, **_k: FakeUser32(0), create=True),
            mock.patch.object(wp.ctypes, "get_last_error", return_value=5, create=True),
            self.assertRaisesRegex(wp.ToolError, "错误码 5"),
        ):
            wp.apply_wallpaper(self.root / "a.jpg")

    def test_scheduler_fires_on_time_and_survives_action_errors(self) -> None:
        now = [1000.0]
        fired: list[float] = []
        errors: list[Exception] = []

        def fake_sleep(seconds: float) -> None:
            now[0] += seconds

        def action() -> None:
            fired.append(now[0])
            if len(fired) == 1:
                raise wp.ToolError("第一次临时失败")

        wp.run_scheduler(
            10,
            action,
            clock=lambda: now[0],
            sleep=fake_sleep,
            should_stop=lambda: now[0] >= 1025,
            on_error=errors.append,
        )
        self.assertEqual(fired, [1010.0, 1020.0])
        self.assertEqual([str(error) for error in errors], ["第一次临时失败"])

    def test_scheduler_does_not_burst_after_long_pause(self) -> None:
        scheduler = wp.Scheduler(10, 0.0)
        self.assertEqual(scheduler.next_due, 10.0)
        self.assertEqual(scheduler.wait_seconds(4.0), 6.0)
        scheduler.mark_fired(35.0)
        self.assertEqual(scheduler.next_due, 45.0)
        self.assertEqual(scheduler.wait_seconds(35.0), 10.0)
        with self.assertRaises(ValueError):
            wp.Scheduler(0, 0.0)

    def test_foreground_visibility_rule_is_conservative(self) -> None:
        screen = (0, 0, 1920, 1080)
        hides = wp.foreground_hides_desktop

        # 桌面、任务栏即使铺满屏幕也不算“遮住”；普通小窗口会露出壁纸。
        self.assertFalse(
            hides("Progman", screen, virtual_screen=screen, maximized=True, monitor_count=1)
        )
        self.assertFalse(
            hides("WorkerW", screen, virtual_screen=screen, maximized=False, monitor_count=1)
        )
        self.assertFalse(
            hides(
                "Shell_TrayWnd",
                screen,
                virtual_screen=screen,
                maximized=False,
                monitor_count=1,
            )
        )
        self.assertFalse(
            hides(
                "Notepad",
                (100, 100, 1100, 800),
                virtual_screen=screen,
                maximized=False,
                monitor_count=1,
            )
        )
        self.assertFalse(
            hides(
                "",
                screen,
                virtual_screen=screen,
                maximized=True,
                monitor_count=1,
            )
        )
        self.assertFalse(
            hides(
                "Notepad",
                None,
                virtual_screen=screen,
                maximized=True,
                monitor_count=1,
            )
        )

        # 全屏窗口单屏、多屏都算；单显示器最大化时任务栏之外的壁纸已被遮住。
        self.assertTrue(
            hides(
                "Chrome_WidgetWin_1",
                screen,
                virtual_screen=screen,
                maximized=True,
                monitor_count=1,
            )
        )
        self.assertTrue(
            hides(
                "Chrome_WidgetWin_1",
                (-8, -8, 1928, 1040),
                virtual_screen=screen,
                maximized=True,
                monitor_count=1,
            )
        )
        self.assertFalse(
            hides(
                "Chrome_WidgetWin_1",
                (-8, -8, 1928, 1040),
                virtual_screen=screen,
                maximized=True,
                monitor_count=2,
            )
        )
        self.assertTrue(
            hides(
                "Chrome_WidgetWin_1",
                (-8, -8, 3848, 1090),
                virtual_screen=(0, 0, 3840, 1080),
                maximized=True,
                monitor_count=2,
            )
        )

    @unittest.skipUnless(os.name == "nt", "仅 Windows 有前台窗口检测")
    def test_desktop_visibility_probe_returns_bool(self) -> None:
        self.assertIsInstance(wp.desktop_is_hidden(), bool)

    def test_corrupt_or_wrongly_shaped_data_files_are_reported(self) -> None:
        self.tool.tags_path.write_text("{not json", encoding="utf-8")
        with self.assertRaisesRegex(wp.ToolError, "无法读取数据文件"):
            self.tool.load_tags()

        self.tool.tags_path.write_text('{"a.jpg": "风景"}', encoding="utf-8")
        with self.assertRaisesRegex(wp.ToolError, "文字列表"):
            self.tool.load_tags()

        self.tool.state_path.write_text('{"last_wallpaper": 123}', encoding="utf-8")
        with self.assertRaisesRegex(wp.ToolError, "last_wallpaper"):
            self.tool.load_state()

        self.tool.config_path.write_text('{"wallpaper_dir": "", "interval_seconds": 0}', encoding="utf-8")
        with self.assertRaisesRegex(wp.ToolError, "wallpaper_dir"):
            self.tool.load_config()

    def test_cli_tag_list_filter_remove_and_error_exit(self) -> None:
        code, stdout, stderr = self.run_cli("tag", "add", "1", "风景", "清爽")
        self.assertEqual((code, stderr), (0, ""))
        self.assertIn("已为 a.jpg 添加标签：风景、清爽", stdout)

        code, stdout, _stderr = self.run_cli("list", "--tag", "风景")
        self.assertEqual(code, 0)
        self.assertIn("[1] a.jpg", stdout)
        self.assertIn("命中 1 / 2 张", stdout)
        self.assertNotIn("b.PNG", stdout)

        code, stdout, _stderr = self.run_cli("list")
        self.assertEqual(code, 0)
        self.assertIn("[1] a.jpg    标签：风景、清爽", stdout)
        self.assertIn("[2] sub/b.PNG    标签：（无）", stdout)

        code, stdout, _stderr = self.run_cli("tag", "remove", "a.jpg", "清爽")
        self.assertEqual(code, 0)
        self.assertIn("已从 a.jpg 删除标签：清爽", stdout)
        self.assertEqual(self.tool.load_tags()["a.jpg"], ["风景"])

        code, _stdout, stderr = self.run_cli("tag", "add", "a.jpg", "  ")
        self.assertEqual(code, 1)
        self.assertIn("错误：", stderr)
        self.assertIn("标签不能为空", stderr)

        code, _stdout, stderr = self.run_cli("switch", "now", "--tag", "不存在")
        self.assertEqual(code, 1)
        self.assertIn("没有符合筛选条件", stderr)

        code, _stdout, stderr = self.run_cli("run", "--tag", "不存在")
        self.assertEqual(code, 1)
        self.assertIn("没有符合筛选条件", stderr)

    def test_cli_switch_now_uses_injected_setter(self) -> None:
        code, stdout, stderr = self.run_cli("switch", "now")
        self.assertEqual((code, stderr), (0, ""))
        self.assertIn("已切换壁纸：a.jpg", stdout)
        code, stdout, _stderr = self.run_cli("switch", "now")
        self.assertEqual(code, 0)
        self.assertIn("已切换壁纸：sub/b.PNG", stdout)

    def test_default_data_dir_can_be_overridden(self) -> None:
        target = self.tmp / "portable-data"
        with mock.patch.dict(os.environ, {"WALLPAPER_HOME": str(target)}):
            self.assertEqual(wp.default_data_dir(), target.resolve())


if __name__ == "__main__":
    unittest.main()
