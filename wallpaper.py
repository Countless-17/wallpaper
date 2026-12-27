#!/usr/bin/env python3
"""轻壁纸：一个单文件的 Windows 命令行壁纸切换工具。

功能：定时/立刻轮换壁纸；给壁纸添加、删除标签；按标签筛选轮换范围。
只需要 Python 标准库。
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable, Sequence


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp"}
DEFAULT_INTERVAL_SECONDS = 30 * 60
VERSION = "1.2.0"
SPI_SETDESKWALLPAPER = 20
SPIF_UPDATEINIFILE = 1
SPIF_SENDCHANGE = 2


class ToolError(Exception):
    """可以直接展示给用户的错误。"""


@dataclass(frozen=True)
class Config:
    wallpaper_dir: Path
    interval_seconds: int


@dataclass(frozen=True)
class SwitchOutcome:
    wallpaper: str
    previous: str | None
    eligible_count: int
    total_count: int
    skipped: tuple[str, ...] = ()


def normalize_tag(raw: str) -> str:
    tag = raw.strip()
    if not tag:
        raise ToolError("标签不能为空，也不能只包含空白字符。")
    if any(char in tag for char in ",，"):
        raise ToolError("标签不能包含逗号；多个标签请用空格分开，例如：tag add 1 风景 清爽")
    if any(ord(char) < 32 or ord(char) == 127 for char in tag):
        raise ToolError("标签不能包含换行或其他控制字符。")
    return tag


def normalize_tags(values: Iterable[str]) -> list[str]:
    result: list[str] = []
    for value in values:
        tag = normalize_tag(value)
        if tag not in result:
            result.append(tag)
    return result


def parse_duration(text: str) -> int:
    """把 30s / 30m / 2h 转成秒数。只接受正整数。"""
    match = re.fullmatch(r"\s*(\d+)\s*([smh])\s*", text.lower())
    if not match:
        raise ToolError("时长格式不正确，示例：30s（秒）、30m（分钟）、2h（小时）。")
    number = int(match.group(1))
    unit = match.group(2)
    if number <= 0:
        raise ToolError("时长必须大于 0。")
    multiplier = {"s": 1, "m": 60, "h": 3600}[unit]
    seconds = number * multiplier
    if seconds > 365 * 24 * 3600:
        raise ToolError("时长太长了，请设置为一年以内。")
    return seconds


def format_duration(seconds: int) -> str:
    if seconds % 3600 == 0:
        return f"{seconds // 3600} 小时"
    if seconds % 60 == 0:
        return f"{seconds // 60} 分钟"
    return f"{seconds} 秒"


def default_data_dir() -> Path:
    """配置、标签和状态放在用户数据目录，不弄脏壁纸文件夹或项目目录。"""
    override = os.environ.get("WALLPAPER_HOME")
    if override:
        return Path(override).expanduser().resolve()
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return (Path(appdata) / "WallpaperTool").resolve()
        return (Path.home() / "WallpaperTool").resolve()
    return (Path.home() / ".wallpaper_tool").resolve()


def _read_json(path: Path, default: object) -> object:
    if not path.exists():
        return default
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise ToolError(f"无法读取数据文件 {path}：{exc}") from exc


def _atomic_write_json(path: Path, payload: object) -> None:
    """先写临时文件再替换，避免程序中断时留下半个 JSON 文件。"""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
        )
    except OSError as exc:
        raise ToolError(f"无法写入数据文件 {path}：{exc}") from exc

    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temporary_path, path)
    except (OSError, TypeError, ValueError) as exc:
        try:
            temporary_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise ToolError(f"无法写入数据文件 {path}：{exc}") from exc


def scan_wallpapers(root: Path) -> list[str]:
    """递归扫描支持的图片，返回按相对路径（正斜杠）排序的列表。"""
    if not root.exists():
        raise ToolError(f"壁纸目录不存在：{root}")
    if not root.is_dir():
        raise ToolError(f"壁纸路径不是文件夹：{root}")

    wallpapers: list[str] = []
    try:
        for path in root.rglob("*"):
            if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS:
                wallpapers.append(path.relative_to(root).as_posix())
    except OSError as exc:
        raise ToolError(f"扫描壁纸目录失败：{root}：{exc}") from exc

    return sorted(set(wallpapers), key=lambda item: (item.casefold(), item))


def filter_wallpapers(
    wallpapers: Sequence[str],
    tags_by_image: dict[str, list[str]],
    required_tags: Iterable[str],
    match: str = "all",
) -> list[str]:
    """筛选壁纸。match=all 要求同时具备所有标签，any 只需具备任意一个。"""
    if match not in {"all", "any"}:
        raise ToolError("筛选方式只能是 all 或 any。")
    required = normalize_tags(required_tags)
    if not required:
        return list(wallpapers)

    result: list[str] = []
    for wallpaper in wallpapers:
        own_tags = set(tags_by_image.get(wallpaper, []))
        if match == "all":
            matched = all(tag in own_tags for tag in required)
        else:
            matched = any(tag in own_tags for tag in required)
        if matched:
            result.append(wallpaper)
    return result


def choose_next(wallpapers: Sequence[str], last_wallpaper: str | None) -> str | None:
    """顺序轮换：返回 last_wallpaper 的下一张；找不到上次的记录则从第一张开始。"""
    if not wallpapers:
        return None
    if last_wallpaper in wallpapers:
        index = wallpapers.index(last_wallpaper)
        return wallpapers[(index + 1) % len(wallpapers)]
    return wallpapers[0]


def apply_wallpaper(path: Path) -> None:
    """真正设置 Windows 桌面壁纸。非 Windows 系统会给出明确错误。"""
    if os.name != "nt":
        raise ToolError("当前版本只支持在 Windows 上设置桌面壁纸。")
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        setter = user32.SystemParametersInfoW
        setter.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_wchar_p, ctypes.c_uint]
        setter.restype = ctypes.c_int
        succeeded = setter(
            SPI_SETDESKWALLPAPER,
            0,
            str(path.resolve()),
            SPIF_UPDATEINIFILE | SPIF_SENDCHANGE,
        )
    except OSError as exc:
        raise ToolError(f"调用 Windows 壁纸接口失败：{exc}") from exc
    if not succeeded:
        error_code = ctypes.get_last_error()
        raise ToolError(
            f"Windows 没有接受这张图片（错误码 {error_code}）：{path.name}"
        )


_DESKTOP_SHELL_CLASSES = {
    "progman",
    "workerw",
    "shell_traywnd",
    "shell_secondarytraywnd",
}


def foreground_hides_desktop(
    window_class: str,
    window_rect: tuple[int, int, int, int] | None,
    *,
    virtual_screen: tuple[int, int, int, int],
    maximized: bool,
    monitor_count: int,
) -> bool:
    """判断前台窗口是否能完全遮住桌面；无法确认时返回 False（宁可不切换）。

    ``virtual_screen`` 是 (x, y, width, height)，窗口矩形是 (left, top, right, bottom)。
    单显示器上最大化窗口会留下任务栏区域，但任务栏同样不透明，所以允许计时。
    多显示器上必须有窗口覆盖整个虚拟桌面，否则其他屏幕仍能看到壁纸。
    """
    if not window_class or window_class.casefold() in _DESKTOP_SHELL_CLASSES:
        return False
    if window_rect is None:
        return False
    left, top, right, bottom = window_rect
    screen_x, screen_y, screen_width, screen_height = virtual_screen
    if (
        left <= screen_x
        and top <= screen_y
        and right >= screen_x + screen_width
        and bottom >= screen_y + screen_height
    ):
        return True
    return bool(maximized and monitor_count == 1)


def desktop_is_hidden() -> bool:
    """Windows 上检查桌面是否被前台窗口可靠地遮住。

    只把「最大化或全屏、足以盖住壁纸」的普通窗口视为安全；在桌面、任务栏、
    轻壁纸的小窗口或任意普通窗口前面时都返回 False，从而暂停自动切换。
    """
    if os.name != "nt":
        return False
    try:
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetForegroundWindow.argtypes = []
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetClassNameW.argtypes = [
            wintypes.HWND,
            wintypes.LPWSTR,
            ctypes.c_int,
        ]
        user32.GetClassNameW.restype = ctypes.c_int
        user32.GetWindowRect.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(wintypes.RECT),
        ]
        user32.GetWindowRect.restype = wintypes.BOOL
        user32.IsZoomed.argtypes = [wintypes.HWND]
        user32.IsZoomed.restype = wintypes.BOOL
        user32.GetSystemMetrics.argtypes = [ctypes.c_int]
        user32.GetSystemMetrics.restype = ctypes.c_int

        window = user32.GetForegroundWindow()
        if not window:
            return False
        class_buffer = ctypes.create_unicode_buffer(256)
        if not user32.GetClassNameW(window, class_buffer, len(class_buffer)):
            return False
        rectangle = wintypes.RECT()
        if not user32.GetWindowRect(window, ctypes.byref(rectangle)):
            return False
        return foreground_hides_desktop(
            class_buffer.value,
            (rectangle.left, rectangle.top, rectangle.right, rectangle.bottom),
            virtual_screen=(
                user32.GetSystemMetrics(76),
                user32.GetSystemMetrics(77),
                user32.GetSystemMetrics(78),
                user32.GetSystemMetrics(79),
            ),
            maximized=bool(user32.IsZoomed(window)),
            monitor_count=user32.GetSystemMetrics(80),
        )
    except (AttributeError, OSError):
        # 拿不到可靠信息时暂停计时，不让用户在能看到桌面时突然看到壁纸变化。
        return False


class Scheduler:
    """按运行时长计算下一次触发点；睡眠错过多个周期时只补一次，不连续刷屏。"""

    def __init__(self, interval_seconds: int, started_at: float):
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be positive")
        self.interval_seconds = interval_seconds
        self.next_due = started_at + interval_seconds

    def wait_seconds(self, now: float) -> float:
        return max(0.0, self.next_due - now)

    def mark_fired(self, now: float) -> None:
        self.next_due += self.interval_seconds
        if self.next_due <= now:
            self.next_due = now + self.interval_seconds


def run_scheduler(
    interval_seconds: int,
    action: Callable[[], None],
    *,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    should_stop: Callable[[], bool] = lambda: False,
    on_error: Callable[[Exception], None] = lambda _exc: None,
) -> None:
    """前台定时循环。使用单调时钟，不受手动调整系统时间影响；可注入 clock/sleep 便于离线测试。"""
    scheduler = Scheduler(interval_seconds, clock())
    while not should_stop():
        wait = scheduler.wait_seconds(clock())
        if wait > 0:
            sleep(min(wait, 1.0))
            continue
        try:
            action()
        except (ToolError, OSError) as exc:
            on_error(exc)
        scheduler.mark_fired(clock())


def _looks_like_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


class WallpaperTool:
    """组合扫描、标签、状态与切换逻辑。测试时可注入假 clock/setter。"""

    def __init__(
        self,
        home: Path | None = None,
        *,
        setter: Callable[[Path], None] = apply_wallpaper,
        clock: Callable[[], float] = time.time,
    ):
        self.home = Path(home).expanduser().resolve() if home is not None else default_data_dir()
        self.config_path = self.home / "config.json"
        self.tags_path = self.home / "tags.json"
        self.state_path = self.home / "state.json"
        self._setter = setter
        self._clock = clock

    def init_config(self, directory: str, interval_seconds: int, force: bool = False) -> tuple[Path, int]:
        if interval_seconds <= 0:
            raise ToolError("切换间隔必须大于 0。")
        # 没有配置文件但仍有旧标签/状态时，它们也是无法判断归属的孤儿数据。
        reset_data = not self.config_path.exists() and (
            self.tags_path.exists() or self.state_path.exists()
        )
        if self.config_path.exists() and not force:
            raise ToolError(
                f"已经初始化过（{self.config_path}）。如需更换壁纸目录，请在 init 后面加 --force。"
            )
        if self.config_path.exists():
            try:
                previous = self.load_config()
            except ToolError:
                # 旧配置损坏时也允许 --force 修复，并清掉无法判断归属的旧数据。
                reset_data = True
            else:
                reset_data = previous.wallpaper_dir != Path(directory).expanduser().resolve()

        root = Path(directory).expanduser().resolve()
        wallpapers = scan_wallpapers(root)
        _atomic_write_json(
            self.config_path,
            {"wallpaper_dir": str(root), "interval_seconds": interval_seconds},
        )
        if reset_data:
            # 标签和轮换记录都按相对路径保存；换了壁纸目录就不应沿用。
            try:
                self.tags_path.unlink(missing_ok=True)
                self.state_path.unlink(missing_ok=True)
            except OSError as exc:
                raise ToolError(f"新配置已保存，但清理旧标签或状态失败：{exc}") from exc
        return root, len(wallpapers)

    def load_config(self) -> Config:
        if not self.config_path.exists():
            raise ToolError(
                '尚未初始化。请先运行：python wallpaper.py init "壁纸文件夹路径" --interval 30m'
            )
        data = _read_json(self.config_path, None)
        if not isinstance(data, dict):
            raise ToolError(f"配置文件格式不正确：{self.config_path}")
        raw_dir = data.get("wallpaper_dir")
        interval = data.get("interval_seconds")
        if not isinstance(raw_dir, str) or not raw_dir.strip():
            raise ToolError(f"配置文件缺少有效的 wallpaper_dir：{self.config_path}")
        if not _looks_like_int(interval) or interval <= 0:
            raise ToolError(f"配置文件里的 interval_seconds 必须是正整数：{self.config_path}")
        return Config(Path(raw_dir), int(interval))

    def load_tags(self) -> dict[str, list[str]]:
        if not self.tags_path.exists():
            return {}
        data = _read_json(self.tags_path, {})
        if not isinstance(data, dict):
            raise ToolError(f"标签文件格式不正确：{self.tags_path}")
        cleaned: dict[str, list[str]] = {}
        for image, raw_tags in data.items():
            if not isinstance(image, str) or not image:
                raise ToolError(f"标签文件里的图片路径无效：{self.tags_path}")
            if not isinstance(raw_tags, list) or any(not isinstance(tag, str) for tag in raw_tags):
                raise ToolError(f"标签文件里 {image} 的标签必须是文字列表：{self.tags_path}")
            try:
                cleaned[image] = normalize_tags(raw_tags)
            except ToolError as exc:
                raise ToolError(f"标签文件里 {image} 的标签无效：{exc}") from exc
        return cleaned

    def save_tags(self, tags: dict[str, list[str]]) -> None:
        _atomic_write_json(self.tags_path, tags)

    def load_state(self) -> dict[str, object]:
        if not self.state_path.exists():
            return {"last_wallpaper": None, "last_switched_at": None}
        data = _read_json(self.state_path, {})
        if not isinstance(data, dict):
            raise ToolError(f"状态文件格式不正确：{self.state_path}")
        last = data.get("last_wallpaper")
        if last is not None and not isinstance(last, str):
            raise ToolError(f"状态文件里的 last_wallpaper 无效：{self.state_path}")
        return {
            "last_wallpaper": last,
            "last_switched_at": data.get("last_switched_at"),
        }

    def save_state(self, state: dict[str, object]) -> None:
        _atomic_write_json(self.state_path, state)

    def library(self) -> list[str]:
        config = self.load_config()
        return scan_wallpapers(config.wallpaper_dir)

    @staticmethod
    def _resolve_image(root: Path, wallpapers: Sequence[str], reference: str) -> str:
        reference = reference.strip()
        if not reference:
            raise ToolError("请提供图片编号或相对路径。")
        if reference.isdigit():
            index = int(reference)
            if 1 <= index <= len(wallpapers):
                return wallpapers[index - 1]
            raise ToolError(f"图片编号 {index} 不存在（当前共有 {len(wallpapers)} 张壁纸）。")

        candidate = Path(reference).expanduser()
        if not candidate.is_absolute():
            candidate = root / candidate
        try:
            relative = candidate.resolve().relative_to(root.resolve()).as_posix()
        except (OSError, ValueError) as exc:
            raise ToolError(
                f"找不到图片，或图片不在壁纸目录内：{reference}。请先用 list 查看可用图片。"
            ) from exc
        if relative not in set(wallpapers):
            raise ToolError(
                f"找不到图片，或它不是支持的格式（JPG/JPEG/PNG/BMP）：{reference}。请先用 list 查看。"
            )
        return relative

    def add_tags(self, reference: str, raw_tags: Iterable[str]) -> tuple[str, list[str], list[str]]:
        requested = normalize_tags(raw_tags)
        if not requested:
            raise ToolError("至少需要提供一个标签。")
        config = self.load_config()
        wallpapers = scan_wallpapers(config.wallpaper_dir)
        image = self._resolve_image(config.wallpaper_dir, wallpapers, reference)
        all_tags = self.load_tags()
        current = all_tags.get(image, [])
        added = [tag for tag in requested if tag not in current]
        skipped = [tag for tag in requested if tag in current]
        if added:
            all_tags[image] = [*current, *added]
            self.save_tags(all_tags)
        return image, added, skipped

    def remove_tags(self, reference: str, raw_tags: Iterable[str]) -> tuple[str, list[str], list[str]]:
        requested = normalize_tags(raw_tags)
        if not requested:
            raise ToolError("至少需要提供一个标签。")
        config = self.load_config()
        wallpapers = scan_wallpapers(config.wallpaper_dir)
        image = self._resolve_image(config.wallpaper_dir, wallpapers, reference)
        all_tags = self.load_tags()
        current = all_tags.get(image, [])
        removed = [tag for tag in requested if tag in current]
        missing = [tag for tag in requested if tag not in current]
        if removed:
            remaining = [tag for tag in current if tag not in removed]
            if remaining:
                all_tags[image] = remaining
            else:
                all_tags.pop(image, None)
            self.save_tags(all_tags)
        return image, removed, missing

    def edit_tag(
        self, reference: str, raw_old: str, raw_new: str
    ) -> tuple[str, str, str]:
        """把一张图片的一个标签原地改成新名字，保持其余标签及顺序不变。"""
        old_tag = normalize_tag(raw_old)
        new_tag = normalize_tag(raw_new)
        config = self.load_config()
        wallpapers = scan_wallpapers(config.wallpaper_dir)
        image = self._resolve_image(config.wallpaper_dir, wallpapers, reference)
        all_tags = self.load_tags()
        current = all_tags.get(image, [])
        if old_tag not in current:
            raise ToolError(f"{image} 没有标签“{old_tag}”。")
        if old_tag == new_tag:
            return image, old_tag, new_tag
        if new_tag in current:
            raise ToolError(f"{image} 已经有标签“{new_tag}”，不能重复。")
        all_tags[image] = [new_tag if tag == old_tag else tag for tag in current]
        self.save_tags(all_tags)
        return image, old_tag, new_tag

    def _snapshot(
        self, required_tags: Iterable[str], match: str
    ) -> tuple[Config, list[str], dict[str, list[str]], list[str]]:
        config = self.load_config()
        wallpapers = scan_wallpapers(config.wallpaper_dir)
        tags = self.load_tags()
        eligible = filter_wallpapers(wallpapers, tags, required_tags, match)
        return config, wallpapers, tags, eligible

    def list_wallpapers(
        self, required_tags: Iterable[str] = (), match: str = "all"
    ) -> tuple[list[tuple[int, str, list[str]]], int]:
        """返回筛选后的 (原编号, 相对路径, 标签) 以及全部壁纸数量。"""
        _config, wallpapers, tags, eligible = self._snapshot(required_tags, match)
        allowed = set(eligible)
        entries = [
            (index, wallpaper, tags.get(wallpaper, []))
            for index, wallpaper in enumerate(wallpapers, start=1)
            if wallpaper in allowed
        ]
        return entries, len(wallpapers)

    @staticmethod
    def _empty_error(total_count: int, required_tags: Iterable[str], match: str) -> ToolError:
        if total_count == 0:
            return ToolError("壁纸目录中没有找到支持的图片（JPG/JPEG/PNG/BMP）。")
        required = normalize_tags(required_tags)
        mode = "同时具备" if match == "all" else "具备任意一个"
        return ToolError(f"没有符合筛选条件的壁纸（需要{mode}：{'、'.join(required)}）。")

    def switch_once(
        self, required_tags: Iterable[str] = (), match: str = "all"
    ) -> SwitchOutcome:
        config, wallpapers, _tags, eligible = self._snapshot(required_tags, match)
        if not eligible:
            raise self._empty_error(len(wallpapers), required_tags, match)

        state = self.load_state()
        last = state.get("last_wallpaper")
        last = last if isinstance(last, str) else None
        next_wallpaper = choose_next(eligible, last)
        assert next_wallpaper is not None
        start = eligible.index(next_wallpaper)
        ordered_candidates = eligible[start:] + eligible[:start]

        failures: list[str] = []
        for wallpaper in ordered_candidates:
            path = config.wallpaper_dir / wallpaper
            try:
                self._setter(path)
            except (ToolError, OSError) as exc:
                failures.append(f"{wallpaper}（{exc}）")
                continue
            switched_at = datetime.fromtimestamp(self._clock()).astimezone().isoformat(
                timespec="seconds"
            )
            self.save_state({"last_wallpaper": wallpaper, "last_switched_at": switched_at})
            return SwitchOutcome(
                wallpaper=wallpaper,
                previous=last,
                eligible_count=len(eligible),
                total_count=len(wallpapers),
                skipped=tuple(failures),
            )

        detail = "；".join(failures)
        raise ToolError(f"所有候选壁纸都没能设置成功，已保留原壁纸：{detail}")


def _add_filter_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--tag",
        dest="tags",
        action="append",
        default=[],
        metavar="标签",
        help="按标签筛选，可重复写多次，例如 --tag 风景 --tag 暗色",
    )
    parser.add_argument(
        "--match",
        choices=("all", "any"),
        default="all",
        help="多个标签的匹配方式：all=全部具备（默认），any=具备任意一个",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wallpaper.py",
        description=f"轻壁纸 v{VERSION}：定时/立刻切换 Windows 壁纸，支持标签增删与按标签筛选。",
    )
    parser.add_argument("--version", action="version", version=f"轻壁纸 v{VERSION}")
    commands = parser.add_subparsers(dest="command", required=True)

    init_parser = commands.add_parser("init", help="设置壁纸文件夹和默认切换间隔")
    init_parser.add_argument("directory", metavar="壁纸目录", help="存放壁纸的文件夹")
    init_parser.add_argument(
        "--interval",
        default="30m",
        metavar="间隔",
        help="默认 30m；支持 30s、30m、2h 这样的写法",
    )
    init_parser.add_argument("--force", action="store_true", help="已经初始化过时覆盖配置")

    list_parser = commands.add_parser("list", help="查看壁纸、编号和标签（可按标签筛选）")
    _add_filter_options(list_parser)

    tag_parser = commands.add_parser("tag", help="给壁纸添加或删除标签")
    tag_commands = tag_parser.add_subparsers(dest="tag_action", required=True)
    add_parser = tag_commands.add_parser("add", help="添加一个或多个标签")
    add_parser.add_argument("image", metavar="图片", help="list 中的编号，或壁纸的相对路径")
    add_parser.add_argument("tags", nargs="+", metavar="标签", help="一个或多个标签，用空格分开")
    remove_parser = tag_commands.add_parser("remove", help="删除一个或多个标签")
    remove_parser.add_argument("image", metavar="图片", help="list 中的编号，或壁纸的相对路径")
    remove_parser.add_argument("tags", nargs="+", metavar="标签", help="一个或多个标签，用空格分开")

    switch_parser = commands.add_parser("switch", help="手动切换壁纸")
    switch_commands = switch_parser.add_subparsers(dest="switch_action", required=True)
    now_parser = switch_commands.add_parser("now", help="立刻切换到下一张")
    _add_filter_options(now_parser)

    run_parser = commands.add_parser("run", help="在前台定时自动切换（按 Ctrl+C 停止）")
    run_parser.add_argument(
        "--interval",
        default=None,
        metavar="间隔",
        help="本次运行的切换间隔，例如 30s、30m、2h；不写则用 init 保存的值",
    )
    _add_filter_options(run_parser)

    return parser


def _print_listing(
    entries: Sequence[tuple[int, str, list[str]]],
    total_count: int,
    required_tags: Iterable[str],
    match: str,
) -> None:
    required = normalize_tags(required_tags)
    if not entries:
        if total_count == 0:
            print("壁纸目录里还没有支持的图片（JPG/JPEG/PNG/BMP）。")
        else:
            mode = "同时具备" if match == "all" else "具备任意一个"
            print(f"没有符合筛选条件的壁纸（需要{mode}：{'、'.join(required)}）。")
        return

    if required:
        mode = "同时具备" if match == "all" else "具备任意一个"
        print(f"筛选条件：{mode} {'、'.join(required)}（命中 {len(entries)} / {total_count} 张）")
    for index, wallpaper, tags in entries:
        tag_text = "、".join(tags) if tags else "（无）"
        print(f"[{index}] {wallpaper}    标签：{tag_text}")
    if required:
        print(f"共 {len(entries)} 张（全部 {total_count} 张）")
    else:
        print(f"共 {total_count} 张")


def _run_command(tool: WallpaperTool, args: argparse.Namespace) -> int:
    required = normalize_tags(args.tags)
    config = tool.load_config()
    interval = parse_duration(args.interval) if args.interval is not None else config.interval_seconds

    entries, total_count = tool.list_wallpapers(args.tags, args.match)
    if not entries:
        raise tool._empty_error(total_count, args.tags, args.match)

    filter_text = ""
    if required:
        mode = "同时具备" if args.match == "all" else "具备任意一个"
        filter_text = f"，筛选标签：{mode} {'、'.join(required)}"
    print(
        f"自动切换已启动：每 {format_duration(interval)} 一次{filter_text}。"
        "保持此窗口运行，按 Ctrl+C 停止。",
        flush=True,
    )

    def switch_action() -> None:
        outcome = tool.switch_once(args.tags, args.match)
        skipped_text = (
            f"（跳过 {len(outcome.skipped)} 张设置失败的图片）" if outcome.skipped else ""
        )
        stamp = datetime.now().strftime("%H:%M:%S")
        print(f"[{stamp}] 已切换壁纸：{outcome.wallpaper}{skipped_text}", flush=True)

    def report_error(exc: Exception) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        print(f"[{stamp}] 自动切换失败，下个周期重试：{exc}", file=sys.stderr, flush=True)

    run_scheduler(
        interval,
        switch_action,
        on_error=report_error,
    )
    return 0


def main(argv: Sequence[str] | None = None, tool: WallpaperTool | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    tool = tool or WallpaperTool()

    try:
        if args.command == "init":
            seconds = parse_duration(args.interval)
            root, count = tool.init_config(args.directory, seconds, force=args.force)
            print(f"已初始化壁纸目录：{root}")
            print(f"默认切换间隔：{format_duration(seconds)}；当前发现 {count} 张支持的图片。")
            print(f"数据目录：{tool.home}")
        elif args.command == "list":
            entries, total_count = tool.list_wallpapers(args.tags, args.match)
            _print_listing(entries, total_count, args.tags, args.match)
        elif args.command == "tag" and args.tag_action == "add":
            image, added, skipped = tool.add_tags(args.image, args.tags)
            if added:
                print(f"已为 {image} 添加标签：{'、'.join(added)}")
            if skipped:
                print(f"这些标签已经有了，未重复添加：{'、'.join(skipped)}")
            if not added:
                print("没有新增标签。")
        elif args.command == "tag" and args.tag_action == "remove":
            image, removed, missing = tool.remove_tags(args.image, args.tags)
            if removed:
                print(f"已从 {image} 删除标签：{'、'.join(removed)}")
            if missing:
                print(f"这些标签本来就不存在，已忽略：{'、'.join(missing)}")
            if not removed:
                print("没有删除任何标签。")
        elif args.command == "switch" and args.switch_action == "now":
            outcome = tool.switch_once(args.tags, args.match)
            for skipped in outcome.skipped:
                print(f"已跳过设置失败的图片：{skipped}", file=sys.stderr)
            print(f"已切换壁纸：{outcome.wallpaper}")
        elif args.command == "run":
            return _run_command(tool, args)
        return 0
    except ToolError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n已停止自动切换。")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
