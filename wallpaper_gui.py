#!/usr/bin/env python3
"""轻壁纸的普通桌面窗口版，使用 Python 标准库 Tkinter。"""

from __future__ import annotations

import re
import shlex
import sys
import time
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

try:
    from PIL import Image, ImageOps, ImageTk
except ImportError:  # Pillow 仅用于图片预览；缺少时其他功能照常工作。
    Image = ImageOps = ImageTk = None

from ai_tags import suggest_tags as suggest_ai_tags
from wallpaper import (
    DEFAULT_INTERVAL_SECONDS,
    VERSION,
    Config,
    ToolError,
    WallpaperTool,
    desktop_is_hidden,
    format_duration,
    parse_duration,
)


MATCH_LABELS = {"all": "同时具备", "any": "具备任意一个"}
LABEL_TO_MATCH = {label: value for value, label in MATCH_LABELS.items()}
BASE_DPI = 96.0
MAX_UI_SCALE = 4.0
AUTO_POLL_INTERVAL_MS = 1000
PREVIEW_WIDTH = 232
PREVIEW_HEIGHT = 150
MIN_LIST_WIDTH = 520


def enable_windows_dpi_awareness() -> bool:
    """在创建 Tk 窗口前声明高 DPI 感知，避免 Windows 位图拉伸整个界面。"""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        user32 = ctypes.windll.user32
        try:
            # Per-monitor aware v2：Windows 10 1703+。
            if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
                return True
        except (AttributeError, OSError):
            pass
        try:
            # PROCESS_PER_MONITOR_DPI_AWARE：Windows 8.1+。
            if ctypes.windll.shcore.SetProcessDpiAwareness(2) == 0:
                return True
        except (AttributeError, OSError):
            pass
        try:
            return bool(user32.SetProcessDPIAware())
        except (AttributeError, OSError):
            pass
    except (AttributeError, OSError):
        pass
    return False


def dpi_scale_for(dpi: float) -> float:
    """把屏幕 DPI 转成界面缩放系数；100% 时保持原始尺寸。"""
    try:
        factor = float(dpi) / BASE_DPI
    except (TypeError, ValueError):
        return 1.0
    if factor <= 0:
        return 1.0
    return min(MAX_UI_SCALE, max(1.0, factor))


def scaled_pixels(value: int, scale: float) -> int:
    """缩放像素常量；字体按磅值由 Tk 自身按 DPI 缩放，不要用它缩字体。"""
    if value == 0:
        return 0
    return max(1, int(round(value * scale)))


def interval_to_input(seconds: int) -> str:
    """把秒数写成界面里易读、可再次解析的短格式。"""
    for suffix, multiplier in (("h", 3600), ("m", 60), ("s", 1)):
        if seconds % multiplier == 0:
            return f"{seconds // multiplier}{suffix}"
    return f"{seconds}s"


def parse_tag_input(text: str) -> list[str]:
    """界面里用空格、逗号或顿号分隔标签；支持用引号包住带空格的标签。"""
    tags: list[str] = []
    for chunk in re.split(r"[,，、]+", text.strip()):
        if not chunk.strip():
            continue
        try:
            parts = shlex.split(chunk, posix=True)
        except ValueError as exc:
            raise ToolError("标签里的引号没有配对，请检查后再试。") from exc
        tags.extend(part for part in parts if part)
    return tags


class WallpaperList(tk.Canvas):
    """自绘壁纸列表：每行显示圆角标签块，文字可编辑，右侧 × 可删除。"""

    def __init__(
        self,
        master: tk.Misc,
        *,
        px: Callable[[int], int],
        on_select: Callable[[], None],
        on_edit_tag: Callable[[str, str, str], bool],
        on_delete_tag: Callable[[str, str], None],
        can_edit: Callable[[], bool],
        on_locked: Callable[[], None],
    ) -> None:
        super().__init__(
            master,
            background="#ffffff",
            highlightthickness=1,
            highlightbackground="#d7dee8",
            highlightcolor="#2f6feb",
            takefocus=True,
            height=px(152),
        )
        self._px = px
        self._on_select = on_select
        self._on_edit_tag = on_edit_tag
        self._on_delete_tag = on_delete_tag
        self._can_edit = can_edit
        self._on_locked = on_locked
        self._entries: dict[str, dict[str, object]] = {}
        self._order: list[str] = []
        self._selected: str | None = None
        self._row_boxes: dict[str, tuple[float, float]] = {}
        self._chip_hits: list[dict[str, object]] = []
        self._scroll_height = 1.0
        self._header: tk.Canvas | None = None
        self._editor: dict[str, object] | None = None
        self._font = tkfont.Font(family="Microsoft YaHei UI", size=10)
        self._bold_font = tkfont.Font(
            family="Microsoft YaHei UI", size=10, weight="bold"
        )
        self._tag_font = tkfont.Font(family="Microsoft YaHei UI", size=9)
        self.bind("<Configure>", lambda _event: self._redraw())
        self.bind("<Button-1>", self._on_click)
        self.bind("<MouseWheel>", self._on_mousewheel)
        self.bind("<Up>", self._on_arrow)
        self.bind("<Down>", self._on_arrow)

    # 兼容原先 Treeview 的最小接口，列表和测试继续使用 get_children/selection/set。
    def insert(
        self,
        parent: str,
        index: str,
        iid: str | None = None,
        values: tuple[object, ...] = (),
    ) -> str:
        if parent != "" or index != "end":
            raise ValueError("WallpaperList 只支持在列表末尾插入。")
        if len(values) < 2:
            raise ValueError("WallpaperList 需要编号和图片两列。")
        number = str(values[0])
        image = str(values[1])
        raw_tags = values[2] if len(values) > 2 else []
        if isinstance(raw_tags, str):
            tags = (
                []
                if raw_tags in ("", "—")
                else [part.strip() for part in raw_tags.split("、") if part.strip()]
            )
        else:
            tags = [str(tag) for tag in raw_tags]
        key = str(iid) if iid is not None else image
        if key not in self._entries:
            self._order.append(key)
        self._entries[key] = {"number": number, "image": image, "tags": tags}
        return key

    def delete(self, *iids: str) -> None:
        for raw_iid in iids:
            iid = str(raw_iid)
            self._entries.pop(iid, None)
            if iid in self._order:
                self._order.remove(iid)
            if self._selected == iid:
                self._selected = None
            if self._editor is not None and self._editor["iid"] == iid:
                self._cancel_edit()

    def get_children(self) -> tuple[str, ...]:
        return tuple(self._order)

    def set(self, iid: str, column: str) -> str:
        entry = self._entries.get(str(iid))
        if entry is None:
            return ""
        if column == "number":
            return str(entry["number"])
        if column == "image":
            return str(entry["image"])
        if column == "tags":
            tags = entry["tags"]
            return "、".join(tags) if tags else "—"
        return ""

    def selection(self) -> tuple[str, ...]:
        return (self._selected,) if self._selected in self._entries else ()

    def selection_set(self, iid: str) -> None:
        iid = str(iid)
        if iid in self._entries:
            self._selected = iid
            self._redraw()

    def see(self, iid: str) -> None:
        box = self._row_boxes.get(str(iid))
        if box is None:
            return
        view_height = max(self.winfo_height(), 1)
        view_top = self.canvasy(0)
        y1, y2 = box
        if y1 < view_top:
            top = y1
        elif y2 > view_top + view_height:
            top = y2 - view_height
        else:
            return
        max_top = max(0.0, self._scroll_height - view_height)
        self.yview_moveto(
            min(max(top, 0.0), max_top) / max(self._scroll_height, 1.0)
        )

    def chips_for(self, iid: str) -> tuple[str, ...]:
        entry = self._entries.get(str(iid))
        return tuple(entry["tags"]) if entry is not None else ()

    def attach_header(self, header: tk.Canvas) -> None:
        self._header = header
        header.bind("<Configure>", lambda _event: self._draw_header())
        self._draw_header()

    def redraw(self) -> None:
        self._redraw()

    # ---------- 绘制 ----------

    def _column_geometry(
        self, width: int
    ) -> tuple[int, int, int, int, int]:
        p = self._px
        margin = p(8)
        number_width = p(54)
        image_width = max(p(210), min(p(360), int(width * 0.36)))
        tag_x = margin + number_width + image_width + p(10)
        tag_width = max(p(120), width - tag_x - p(14))
        return margin, number_width, image_width, tag_x, tag_width

    def _chip_width(self, tag: str, max_width: int) -> int:
        p = self._px
        full_width = self._tag_font.measure(tag) + p(8) + p(20) + p(6)
        return max(p(48), min(max_width, full_width))

    def _layout_chips(
        self, tags: list[str], max_width: int
    ) -> tuple[list[tuple[str, int, int, int]], int, int]:
        p = self._px
        chip_height = p(24)
        gap_x = p(6)
        gap_y = p(5)
        placements: list[tuple[str, int, int, int]] = []
        line = 0
        x = 0
        for tag in tags:
            width = self._chip_width(tag, max_width)
            if x > 0 and x + width > max_width:
                x = 0
                line += 1
            placements.append((tag, x, line * (chip_height + gap_y), width))
            x += width + gap_x
        content_height = (
            (line + 1) * chip_height + line * gap_y if placements else chip_height
        )
        return placements, content_height, chip_height

    @staticmethod
    def _fit_text(text: str, font: tkfont.Font, max_width: int) -> str:
        if max_width <= 0:
            return ""
        if font.measure(text) <= max_width:
            return text
        low, high = 0, len(text)
        while low < high:
            middle = (low + high + 1) // 2
            if font.measure(text[:middle] + "…") <= max_width:
                low = middle
            else:
                high = middle - 1
        return text[:low] + "…" if low else "…"

    def _rounded_rectangle(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        radius: int,
        **options: object,
    ) -> int:
        r = min(radius, (x2 - x1) / 2, (y2 - y1) / 2)
        points = (
            x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
            x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
            x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
        )
        return self.create_polygon(
            points, smooth=True, splinesteps=16, **options
        )

    def _draw_header(self) -> None:
        header = self._header
        if header is None:
            return
        p = self._px
        width = max(header.winfo_width(), self._px(MIN_LIST_WIDTH))
        height = max(header.winfo_height(), self._px(30))
        margin, number_width, image_width, tag_x, _tag_width = (
            self._column_geometry(width)
        )
        header.delete("all")
        header.create_rectangle(0, 0, width, height, fill="#eef2f7", outline="")
        header.create_text(
            margin + number_width / 2,
            height / 2,
            text="编号",
            font=self._bold_font,
            fill="#475569",
        )
        header.create_text(
            margin + number_width + p(6),
            height / 2,
            text="图片（相对壁纸文件夹）",
            anchor="w",
            font=self._bold_font,
            fill="#475569",
        )
        header.create_text(
            tag_x,
            height / 2,
            text="标签（点击文字修改，点 × 删除）",
            anchor="w",
            font=self._bold_font,
            fill="#475569",
        )
        header.create_line(margin, height - 1, width - margin, height - 1, fill="#cbd5e1")

    def _redraw(self) -> None:
        previous_view = self.yview()[0]
        self._cancel_edit()
        tk.Canvas.delete(self, "all")
        self._row_boxes.clear()
        self._chip_hits.clear()
        p = self._px
        width = max(self.winfo_width(), self._px(MIN_LIST_WIDTH))
        margin, number_width, image_width, tag_x, tag_width = (
            self._column_geometry(width)
        )
        y = float(p(2))
        for position, iid in enumerate(self._order):
            entry = self._entries.get(iid)
            if entry is None:
                continue
            tags = [str(tag) for tag in entry["tags"]]
            placements, content_height, chip_height = self._layout_chips(
                tags, tag_width
            )
            row_height = max(p(40), content_height + 2 * p(9))
            y1, y2 = y, y + row_height
            background = (
                "#eaf2ff"
                if iid == self._selected
                else ("#ffffff" if position % 2 == 0 else "#f8fafc")
            )
            self.create_rectangle(
                margin, y1, width - margin, y2, fill=background, outline=""
            )
            self.create_line(
                margin, y2, width - margin, y2, fill="#e5e9f0"
            )
            self._row_boxes[iid] = (y1, y2)
            middle = (y1 + y2) / 2
            self.create_text(
                margin + number_width / 2,
                middle,
                text=str(entry["number"]),
                font=self._font,
                fill="#334155",
            )
            image = str(entry["image"])
            self.create_text(
                margin + number_width + p(6),
                middle,
                text=self._fit_text(image, self._font, image_width - p(4)),
                anchor="w",
                font=self._font,
                fill="#0f172a",
            )
            if not tags:
                self.create_text(
                    tag_x + p(4),
                    middle,
                    text="— 暂无标签",
                    anchor="w",
                    font=self._tag_font,
                    fill="#94a3b8",
                )
            else:
                chips_top = y1 + (row_height - content_height) / 2
                for tag, dx, dy, chip_width in placements:
                    x1 = tag_x + dx
                    x2 = x1 + chip_width
                    cy1 = chips_top + dy
                    cy2 = cy1 + chip_height
                    close_x = x2 - p(20)
                    self._rounded_rectangle(
                        x1,
                        cy1,
                        x2,
                        cy2,
                        p(12),
                        fill="#eff6ff",
                        outline="#9ec5fe",
                        width=1,
                    )
                    text_max = max(p(12), close_x - p(2) - x1 - p(8))
                    self.create_text(
                        x1 + p(8),
                        (cy1 + cy2) / 2,
                        text=self._fit_text(tag, self._tag_font, text_max),
                        anchor="w",
                        font=self._tag_font,
                        fill="#1d4ed8",
                    )
                    self.create_text(
                        close_x + p(10),
                        (cy1 + cy2) / 2,
                        text="×",
                        font=self._tag_font,
                        fill="#64748b",
                    )
                    self._chip_hits.append(
                        {
                            "iid": iid,
                            "image": image,
                            "tag": tag,
                            "x1": x1,
                            "y1": cy1,
                            "x2": x2,
                            "y2": cy2,
                            "close_x": close_x,
                        }
                    )
            y = y2
        self._scroll_height = max(y, float(self.winfo_height()), 1.0)
        self.configure(scrollregion=(0, 0, width, self._scroll_height))
        self.yview_moveto(previous_view)
        self._draw_header()

    # ---------- 交互 ----------

    def _on_click(self, event: tk.Event) -> str:
        self._cancel_edit()
        x = float(self.canvasx(event.x))
        y = float(self.canvasy(event.y))
        for hit in reversed(self._chip_hits):
            if (
                float(hit["x1"]) <= x <= float(hit["x2"])
                and float(hit["y1"]) <= y <= float(hit["y2"])
            ):
                iid = str(hit["iid"])
                image = str(hit["image"])
                tag = str(hit["tag"])
                self._selected = iid
                self._redraw()
                self.focus_set()
                self._on_select()
                if not self._can_edit():
                    self._on_locked()
                    return "break"
                if x >= float(hit["close_x"]):
                    self._on_delete_tag(image, tag)
                else:
                    self._begin_edit(image, tag)
                return "break"
        for iid, (y1, y2) in self._row_boxes.items():
            if y1 <= y < y2:
                self._selected = iid
                self._redraw()
                self.focus_set()
                self._on_select()
                return "break"
        return "break"

    def _on_mousewheel(self, event: tk.Event) -> str:
        if not self._order:
            return "break"
        self.yview_scroll(-3 if event.delta > 0 else 3, "units")
        return "break"

    def _on_arrow(self, event: tk.Event) -> str:
        if not self._order:
            return "break"
        try:
            index = self._order.index(self._selected) if self._selected else -1
        except ValueError:
            index = -1
        if event.keysym == "Down":
            index = 0 if index < 0 else min(len(self._order) - 1, index + 1)
        else:
            index = len(self._order) - 1 if index < 0 else max(0, index - 1)
        self._selected = self._order[index]
        self._redraw()
        self.see(self._selected)
        self.focus_set()
        self._on_select()
        return "break"

    def _begin_edit(self, image: str, tag: str) -> None:
        hit = next(
            (
                item
                for item in self._chip_hits
                if item["image"] == image and item["tag"] == tag
            ),
            None,
        )
        if hit is None:
            return
        p = self._px
        width = max(p(130), min(int(hit["x2"]) - int(hit["x1"]), p(260)))
        entry = tk.Entry(
            self,
            font=self._tag_font,
            relief="solid",
            borderwidth=1,
            highlightthickness=0,
            background="#ffffff",
            foreground="#1e3a8a",
        )
        entry.insert(0, tag)
        entry.select_range(0, "end")
        window = self.create_window(
            int(hit["x1"]),
            int(hit["y1"]),
            anchor="nw",
            window=entry,
            width=width,
            height=max(p(20), int(hit["y2"]) - int(hit["y1"]) - p(2)),
        )
        entry.bind("<Return>", self._commit_edit)
        entry.bind("<Escape>", self._escape_edit)
        self._editor = {
            "iid": hit["iid"],
            "image": image,
            "tag": tag,
            "entry": entry,
            "window": window,
        }
        entry.focus_set()

    def _commit_edit(self, _event: tk.Event | None = None) -> str:
        editor = self._editor
        if editor is None:
            return "break"
        entry = editor["entry"]
        new_tag = entry.get()
        if new_tag == editor["tag"]:
            self._cancel_edit(focus=True)
            return "break"
        if self._on_edit_tag(str(editor["image"]), str(editor["tag"]), new_tag):
            if self._editor is editor:
                self._cancel_edit(focus=True)
        else:
            entry.focus_set()
        return "break"

    def _escape_edit(self, _event: tk.Event | None = None) -> str:
        self._cancel_edit(focus=True)
        return "break"

    def _cancel_edit(self, *, focus: bool = False) -> None:
        editor = self._editor
        if editor is None:
            return
        self._editor = None
        entry = editor["entry"]
        try:
            tk.Canvas.delete(self, editor["window"])
        except tk.TclError:
            pass
        try:
            entry.destroy()
        except tk.TclError:
            pass
        if focus:
            try:
                self.focus_set()
            except tk.TclError:
                pass


class WallpaperApp:
    """主窗口。只做界面编排，扫描、标签与切换规则全部复用 wallpaper.py。"""

    def __init__(
        self,
        root: tk.Tk,
        *,
        tool: WallpaperTool | None = None,
        auto_clock: Callable[[], float] | None = None,
        desktop_hidden: Callable[[], bool] | None = None,
        tag_suggester: Callable[[str, list[str]], list[str]] | None = None,
        confirm_ai_tags: Callable[[str, list[str]], list[str] | None] | None = None,
    ):
        self.root = root
        self.tool = tool if tool is not None else WallpaperTool()
        self._auto_clock = auto_clock if auto_clock is not None else time.monotonic
        self._desktop_hidden = (
            desktop_hidden if desktop_hidden is not None else desktop_is_hidden
        )
        self._tag_suggester = (
            tag_suggester if tag_suggester is not None else suggest_ai_tags
        )
        self._confirm_ai_tags = (
            confirm_ai_tags
            if confirm_ai_tags is not None
            else self._confirm_ai_tags_dialog
        )
        self._saved_config: Config | None = None
        self._filter_tags: list[str] = []
        self._filter_match = "all"
        self._displayed_entries: list[tuple[int, str, list[str]]] = []
        self._displayed_total = 0
        self._iid_by_image: dict[str, str] = {}
        self._image_by_iid: dict[str, str] = {}

        self._auto_running = False
        self._auto_after_id: str | None = None
        self._auto_interval = 0
        self._auto_tags: list[str] = []
        self._auto_match = "all"
        self._auto_remaining = 0.0
        self._auto_last_check = 0.0
        self._auto_paused = False
        self._ui_scale = dpi_scale_for(float(root.winfo_fpixels("1i")))

        self.folder_var = tk.StringVar()
        self.interval_var = tk.StringVar(value=interval_to_input(DEFAULT_INTERVAL_SECONDS))
        self.auto_status_var = tk.StringVar(value="自动切换未启动")
        self.filter_var = tk.StringVar()
        self.match_var = tk.StringVar(value=MATCH_LABELS["all"])
        self.summary_var = tk.StringVar()
        self.hint_var = tk.StringVar()
        self.tag_var = tk.StringVar()
        self.status_var = tk.StringVar(value="就绪")
        self.preview_caption_var = tk.StringVar(value="未选择图片")
        self._preview_photo: object | None = None

        self._build_style()
        self._build_ui()
        self._load_initial_state()
        self.root.update_idletasks()
        self.root.minsize(
            max(self._px(860), self.root.winfo_reqwidth()),
            max(self._px(700), self.root.winfo_reqheight()),
        )
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    # ---------- 界面构建 ----------

    def _px(self, value: int) -> int:
        return scaled_pixels(value, self._ui_scale)

    def _build_style(self) -> None:
        self.root.title(f"轻壁纸 v{VERSION}")
        self.root.geometry(f"{self._px(960)}x{self._px(700)}")
        self.root.minsize(self._px(840), self._px(610))
        style = ttk.Style(self.root)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure(".", font=("Microsoft YaHei UI", 10))
        style.configure("Title.TLabel", font=("Microsoft YaHei UI", 20, "bold"))
        style.configure("Muted.TLabel", foreground="#666666")
        style.configure(
            "PreviewTitle.TLabel",
            font=("Microsoft YaHei UI", 10, "bold"),
            foreground="#334155",
        )

    def _build_ui(self) -> None:
        p = self._px
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main = ttk.Frame(self.root, padding=(p(18), p(12), p(18), p(10)))
        main.grid(row=0, column=0, sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(4, weight=1)

        header = ttk.Frame(main)
        header.grid(row=0, column=0, sticky="ew", pady=(0, p(6)))
        ttk.Label(header, text="轻壁纸", style="Title.TLabel").pack(side="left")
        ttk.Label(
            header, text="只换喜欢的，给桌面留一点新鲜感。", style="Muted.TLabel"
        ).pack(side="left", padx=(p(14), 0), pady=(p(8), 0))

        self._build_settings(main)
        self._build_actions(main)
        self._build_filter(main)
        self._build_library(main)

        ttk.Separator(main, orient="horizontal").grid(
            row=5, column=0, sticky="ew", pady=(p(8), p(4))
        )
        ttk.Label(main, textvariable=self.status_var).grid(
            row=6, column=0, sticky="w"
        )
        self._set_auto_controls_state()

    def _build_settings(self, parent: ttk.Frame) -> None:
        p = self._px
        frame = ttk.LabelFrame(parent, text=" 壁纸与间隔 ", padding=(p(12), p(6)))
        frame.grid(row=1, column=0, sticky="ew")
        frame.columnconfigure(1, weight=1)

        ttk.Label(frame, text="壁纸文件夹").grid(
            row=0, column=0, sticky="w", padx=(0, p(10)), pady=p(3)
        )
        self.folder_entry = ttk.Entry(
            frame, textvariable=self.folder_var, state="readonly"
        )
        self.folder_entry.grid(row=0, column=1, sticky="ew", pady=p(3))
        self.folder_button = ttk.Button(
            frame, text="选择文件夹…", command=self._choose_folder
        )
        self.folder_button.grid(row=0, column=2, padx=(p(8), 0), pady=p(3))

        ttk.Label(frame, text="切换间隔").grid(
            row=1, column=0, sticky="w", padx=(0, p(10)), pady=p(3)
        )
        interval_line = ttk.Frame(frame)
        interval_line.grid(row=1, column=1, sticky="w", pady=p(3))
        self.interval_entry = ttk.Entry(
            interval_line, textvariable=self.interval_var, width=12
        )
        self.interval_entry.pack(side="left")
        ttk.Label(
            interval_line,
            text="例如 30s、30m、2h；最长为一年",
            style="Muted.TLabel",
        ).pack(side="left", padx=(p(10), 0))
        self.save_button = ttk.Button(
            frame, text="保存设置", command=self._save_interval
        )
        self.save_button.grid(row=1, column=2, padx=(p(8), 0), pady=p(3))
        self.interval_entry.bind("<Return>", lambda _event: self._save_interval())

    def _build_actions(self, parent: ttk.Frame) -> None:
        p = self._px
        bar = ttk.Frame(parent)
        bar.grid(row=2, column=0, sticky="ew", pady=(p(8), 0))
        self.switch_button = ttk.Button(
            bar, text="立刻切换", command=self._switch_now
        )
        self.switch_button.pack(side="left")
        self.start_button = ttk.Button(
            bar, text="开始自动切换", command=self._start_auto
        )
        self.start_button.pack(side="left", padx=(p(8), 0))
        self.stop_button = ttk.Button(
            bar, text="停止", command=self._stop_auto, state="disabled"
        )
        self.stop_button.pack(side="left", padx=(p(8), 0))
        ttk.Label(
            bar, textvariable=self.auto_status_var, style="Muted.TLabel"
        ).pack(side="right")

    def _build_filter(self, parent: ttk.Frame) -> None:
        p = self._px
        frame = ttk.LabelFrame(parent, text=" 按标签筛选 ", padding=(p(12), p(6)))
        frame.grid(row=3, column=0, sticky="ew", pady=(p(8), 0))
        frame.columnconfigure(1, weight=1)

        ttk.Label(frame, text="标签").grid(
            row=0, column=0, sticky="w", padx=(0, p(8)), pady=p(2)
        )
        self.filter_entry = ttk.Entry(frame, textvariable=self.filter_var)
        self.filter_entry.grid(row=0, column=1, sticky="ew", padx=(0, p(10)), pady=p(2))
        ttk.Label(frame, text="匹配").grid(
            row=0, column=2, sticky="w", padx=(0, p(6)), pady=p(2)
        )
        self.match_box = ttk.Combobox(
            frame,
            textvariable=self.match_var,
            values=tuple(MATCH_LABELS.values()),
            state="readonly",
            width=12,
        )
        self.match_box.grid(row=0, column=3, padx=(0, p(8)), pady=p(2))
        self.filter_button = ttk.Button(
            frame, text="筛选", command=self._apply_filter
        )
        self.filter_button.grid(row=0, column=4, padx=(0, p(6)), pady=p(2))
        self.clear_filter_button = ttk.Button(
            frame, text="清除筛选", command=self._clear_filter
        )
        self.clear_filter_button.grid(row=0, column=5, pady=p(2))
        ttk.Label(
            frame,
            text='多个标签用空格或逗号分开；带空格的标签请写成 "蓝色 天空"。',
            style="Muted.TLabel",
        ).grid(row=1, column=0, columnspan=6, sticky="w", pady=(p(4), 0))
        self.filter_entry.bind("<Return>", lambda _event: self._apply_filter())

    def _build_library(self, parent: ttk.Frame) -> None:
        p = self._px
        frame = ttk.LabelFrame(parent, text=" 壁纸列表 ", padding=(p(12), p(6)))
        frame.grid(row=4, column=0, sticky="nsew", pady=(p(8), 0))
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)

        ttk.Label(frame, textvariable=self.summary_var).grid(
            row=0, column=0, sticky="w", pady=(0, p(4))
        )
        tree_box = ttk.Frame(frame)
        tree_box.grid(row=1, column=0, sticky="nsew")
        tree_box.columnconfigure(0, weight=1)
        tree_box.rowconfigure(1, weight=1)

        self.list_header = tk.Canvas(
            tree_box,
            height=p(30),
            highlightthickness=0,
            background="#eef2f7",
        )
        self.list_header.grid(row=0, column=0, sticky="ew")
        self.tree = WallpaperList(
            tree_box,
            px=self._px,
            on_select=self._on_tree_select,
            on_edit_tag=self._edit_tag_chip,
            on_delete_tag=self._delete_tag_chip,
            can_edit=lambda: not self._auto_running,
            on_locked=lambda: self._set_status(
                "自动切换中，停止后可编辑或删除标签。"
            ),
        )
        self.tree.grid(row=1, column=0, sticky="nsew")
        vertical = ttk.Scrollbar(
            tree_box, orient="vertical", command=self.tree.yview
        )
        vertical.grid(row=1, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=vertical.set)
        self.tree.attach_header(self.list_header)

        ttk.Label(
            frame, textvariable=self.hint_var, style="Muted.TLabel"
        ).grid(row=2, column=0, sticky="w", pady=(p(6), 0))

        tag_bar = ttk.Frame(frame)
        tag_bar.grid(row=3, column=0, sticky="ew", pady=(p(8), 0))
        ttk.Label(tag_bar, text="选中图片的标签").pack(side="left", padx=(0, p(8)))
        self.tag_entry = ttk.Entry(tag_bar, textvariable=self.tag_var, width=32)
        self.tag_entry.pack(side="left", fill="x", expand=True)
        self.add_tags_button = ttk.Button(
            tag_bar, text="添加标签", command=self._add_tags_to_selection
        )
        self.add_tags_button.pack(side="left", padx=(p(8), 0))
        self.ai_tags_button = ttk.Button(
            tag_bar, text="AI 建议标签", command=self._suggest_tags_for_selection
        )
        self.ai_tags_button.pack(side="left", padx=(p(6), 0))
        self.tag_entry.bind(
            "<Return>", lambda _event: self._add_tags_to_selection()
        )
        self._build_preview(frame)

    def _build_preview(self, parent: ttk.Frame) -> None:
        p = self._px
        self._preview_width = p(PREVIEW_WIDTH)
        self._preview_height = p(PREVIEW_HEIGHT)
        box = ttk.Frame(parent)
        box.grid(row=0, column=1, rowspan=4, sticky="new", padx=(p(12), 0))
        ttk.Label(box, text="图片预览", style="PreviewTitle.TLabel").pack(
            anchor="w", pady=(0, p(4))
        )
        self.preview_canvas = tk.Canvas(
            box,
            width=self._preview_width,
            height=self._preview_height,
            background="#eef2f7",
            highlightthickness=1,
            highlightbackground="#d7dee8",
        )
        self.preview_canvas.pack()
        ttk.Label(
            box,
            textvariable=self.preview_caption_var,
            style="Muted.TLabel",
            wraplength=self._preview_width,
            justify="left",
        ).pack(anchor="w", pady=(p(4), 0))

    # ---------- 初始状态与列表 ----------

    def _load_initial_state(self) -> None:
        try:
            config = self.tool.load_config()
        except ToolError as exc:
            self._saved_config = None
            self.folder_var.set("（尚未选择壁纸文件夹）")
            self._refresh_view()
            if self.tool.config_path.exists():
                self._set_status(f"读取现有设置失败：{exc}")
            else:
                self._set_status("请先选择一个壁纸文件夹。")
            return
        self._saved_config = config
        self.folder_var.set(str(config.wallpaper_dir))
        self.interval_var.set(interval_to_input(config.interval_seconds))
        self._refresh_view()
        self._set_status("已加载现有设置。")

    def _set_status(self, message: str) -> None:
        self.status_var.set(message)

    def _show_error(self, message: str) -> None:
        self._set_status(message)
        messagebox.showerror("轻壁纸", message, parent=self.root)

    def _selected_images(self) -> list[str]:
        return [
            self._image_by_iid[iid]
            for iid in self.tree.selection()
            if iid in self._image_by_iid
        ]

    def _selected_image(self) -> str | None:
        images = self._selected_images()
        return images[0] if images else None

    def _refresh_view(self) -> None:
        selected = set(self._selected_images())
        self.tree.delete(*self.tree.get_children())
        self._iid_by_image.clear()
        self._image_by_iid.clear()
        self._displayed_entries = []
        self._displayed_total = 0
        try:
            entries, total = self.tool.list_wallpapers(
                self._filter_tags, self._filter_match
            )
        except ToolError as exc:
            if not self.tool.config_path.exists():
                self.summary_var.set("尚未设置壁纸文件夹")
                self.hint_var.set("点击上方“选择文件夹…”开始使用。")
            else:
                self.summary_var.set("无法读取壁纸列表")
                self.hint_var.set(str(exc))
            self._update_tag_buttons()
            self._update_preview()
            return

        self._displayed_entries = entries
        self._displayed_total = total
        for index, image, tags in entries:
            iid = str(index)
            self.tree.insert(
                "",
                "end",
                iid=iid,
                values=(index, image, list(tags)),
            )
            self._iid_by_image[image] = iid
            self._image_by_iid[iid] = image

        self.tree.redraw()
        # scrollregion 要在 redraw 后才有完整高度，此时再归零才可靠。
        self.tree.yview_moveto(0.0)
        restored = [
            self._iid_by_image[image]
            for image in selected
            if image in self._iid_by_image
        ]
        if restored:
            self.tree.selection_set(restored[0])
            self.tree.see(restored[0])

        if self._filter_tags:
            self.summary_var.set(f"筛选命中 {len(entries)} / {total} 张")
        else:
            self.summary_var.set(f"共 {total} 张图片")
        if entries:
            self.hint_var.set(
                "点击标签文字即可修改，按 Enter 保存、Esc 取消；点击 × 直接删除该标签。"
            )
        elif total == 0:
            self.hint_var.set(
                "这个文件夹里还没有 JPG/JPEG/PNG/BMP 图片，可以放入图片后重新选择文件夹。"
            )
        else:
            self.hint_var.set(
                "没有符合当前标签条件的壁纸，可以调整条件或点击“清除筛选”。"
            )
        self._update_tag_buttons()
        self._update_preview()

    def _update_tag_buttons(self) -> None:
        enabled = not self._auto_running and bool(self.tree.selection())
        state = "normal" if enabled else "disabled"
        for widget in (
            self.tag_entry,
            self.add_tags_button,
            self.ai_tags_button,
        ):
            widget.configure(state=state)

    def _on_tree_select(self, _event: tk.Event | None = None) -> None:
        self._update_tag_buttons()
        self._update_preview()

    def _show_preview_message(self, message: str) -> None:
        self._preview_photo = None
        self.preview_canvas.delete("all")
        self.preview_canvas.create_text(
            self._preview_width / 2,
            self._preview_height / 2,
            text=message,
            width=max(self._px(80), self._preview_width - self._px(24)),
            justify="center",
            fill="#64748b",
            font=("Microsoft YaHei UI", 9),
            tags=("preview-placeholder",),
        )

    def _update_preview(self) -> None:
        image = self._selected_image()
        if image is None:
            self.preview_caption_var.set("未选择图片")
            self._show_preview_message("在左侧列表选择图片，即可在这里预览")
            return
        self.preview_caption_var.set(image)
        if self._saved_config is None:
            self._show_preview_message("请先选择壁纸文件夹")
            return
        if Image is None or ImageOps is None or ImageTk is None:
            self._show_preview_message("当前环境缺少 Pillow，无法显示预览。")
            return
        path = self._saved_config.wallpaper_dir / image
        try:
            with Image.open(path) as source:
                preview = ImageOps.exif_transpose(source)
                preview.load()
                width, height = preview.size
                resampling = getattr(
                    getattr(Image, "Resampling", Image), "LANCZOS"
                )
                preview.thumbnail(
                    (self._preview_width, self._preview_height), resampling
                )
                if preview.mode not in ("RGB", "RGBA"):
                    preview = preview.convert("RGBA")
                photo = ImageTk.PhotoImage(preview)
        except Exception:
            # 预览是辅助功能；单张图片损坏或不支持时不影响列表、标签和切换。
            self.preview_caption_var.set(f"{image} · 无法预览")
            self._show_preview_message(
                "无法读取这张图片，可能已损坏或格式不受支持。"
            )
            return
        self._preview_photo = photo
        self.preview_canvas.delete("all")
        self.preview_canvas.create_image(
            self._preview_width / 2,
            self._preview_height / 2,
            image=photo,
            anchor="center",
            tags=("preview-image",),
        )
        self.preview_caption_var.set(f"{image} · {width}×{height}")

    # ---------- 设置与筛选 ----------

    def _parse_interval_field(self) -> int | None:
        try:
            return parse_duration(self.interval_var.get())
        except ToolError as exc:
            self._show_error(str(exc))
            return None

    def _reset_filter(self) -> None:
        self.filter_var.set("")
        self.match_var.set(MATCH_LABELS["all"])
        self._filter_tags = []
        self._filter_match = "all"

    def _choose_folder(self) -> None:
        interval = self._parse_interval_field()
        if interval is None:
            return
        initial = (
            str(self._saved_config.wallpaper_dir)
            if self._saved_config is not None
            else str(Path.home())
        )
        selected = filedialog.askdirectory(
            parent=self.root,
            initialdir=initial,
            title="选择壁纸文件夹",
            mustexist=True,
        )
        if not selected:
            return
        target = Path(selected).expanduser().resolve()
        needs_reset = False
        if self._saved_config is not None:
            needs_reset = self._saved_config.wallpaper_dir != target
        elif any(
            path.exists()
            for path in (
                self.tool.config_path,
                self.tool.tags_path,
                self.tool.state_path,
            )
        ):
            needs_reset = True
        if needs_reset:
            confirmed = messagebox.askyesno(
                "更换壁纸文件夹",
                "更换文件夹会清空原来的标签和轮换记录，新的文件夹会从现在开始使用。\n\n是否继续？",
                parent=self.root,
            )
            if not confirmed:
                return
        self._apply_folder(target, interval)

    def _apply_folder(self, target: Path, interval: int) -> bool:
        try:
            self.tool.init_config(str(target), interval, force=True)
            self._saved_config = self.tool.load_config()
        except ToolError as exc:
            self._show_error(str(exc))
            return False
        self.folder_var.set(str(self._saved_config.wallpaper_dir))
        self.interval_var.set(interval_to_input(self._saved_config.interval_seconds))
        self._reset_filter()
        self.tag_var.set("")
        self._refresh_view()
        self._set_status(
            f"已选择壁纸文件夹：共 {self._displayed_total} 张图片。"
        )
        return True

    def _save_interval(self) -> bool:
        interval = self._parse_interval_field()
        if interval is None:
            return False
        if self._saved_config is None:
            self._show_error("请先点击“选择文件夹…”设置壁纸文件夹。")
            return False
        try:
            self.tool.init_config(
                str(self._saved_config.wallpaper_dir), interval, force=True
            )
            self._saved_config = self.tool.load_config()
        except ToolError as exc:
            self._show_error(str(exc))
            return False
        self.interval_var.set(interval_to_input(self._saved_config.interval_seconds))
        self._refresh_view()
        self._set_status(
            f"设置已保存：每 {format_duration(self._saved_config.interval_seconds)} 切换一次。"
        )
        return True

    def _apply_filter(self) -> None:
        try:
            tags = parse_tag_input(self.filter_var.get())
        except ToolError as exc:
            self._show_error(str(exc))
            return
        self._filter_tags = tags
        self._filter_match = LABEL_TO_MATCH.get(self.match_var.get(), "all")
        self._refresh_view()
        self._set_status(f"筛选已应用：显示 {len(self._displayed_entries)} 张。")

    def _clear_filter(self) -> None:
        self._reset_filter()
        self._refresh_view()
        self._set_status("已清除筛选，显示全部壁纸。")

    # ---------- 标签编辑 ----------

    def _tag_field(self) -> list[str] | None:
        try:
            tags = parse_tag_input(self.tag_var.get())
        except ToolError as exc:
            self._show_error(str(exc))
            return None
        if not tags:
            self._show_error("请输入一个或多个标签，多个标签用空格或逗号分开。")
            return None
        return tags

    def _add_tags_to_selection(self) -> None:
        image = self._selected_image()
        if image is None:
            self._show_error("请先在列表中选中一张图片。")
            return
        tags = self._tag_field()
        if tags is None:
            return
        try:
            image, added, skipped = self.tool.add_tags(image, tags)
        except ToolError as exc:
            self._show_error(str(exc))
            return
        self.tag_var.set("")
        self._refresh_view()
        if added:
            message = f"已为 {image} 添加标签：{'、'.join(added)}。"
            if skipped:
                message += f" 已存在并忽略：{'、'.join(skipped)}。"
        else:
            message = f"{image} 已经具有这些标签，没有重复添加。"
        self._set_status(message)

    def _edit_tag_chip(self, image: str, old_tag: str, new_tag: str) -> bool:
        """保存圆角标签块的原地编辑；失败时保留输入框和旧标签。"""
        if self._auto_running:
            self._set_status("自动切换中，停止后可编辑或删除标签。")
            return False
        try:
            image, old_tag, new_tag = self.tool.edit_tag(image, old_tag, new_tag)
        except ToolError as exc:
            self._show_error(str(exc))
            return False
        self._refresh_view()
        if old_tag == new_tag:
            self._set_status(f"{image} 的标签没有变化。")
        else:
            self._set_status(
                f"已把 {image} 的标签“{old_tag}”改为“{new_tag}”。"
            )
        return True

    def _delete_tag_chip(self, image: str, tag: str) -> None:
        """删除圆角标签块所代表的那一个标签。"""
        if self._auto_running:
            self._set_status("自动切换中，停止后可编辑或删除标签。")
            return
        try:
            image, removed, _missing = self.tool.remove_tags(image, [tag])
        except ToolError as exc:
            self._show_error(str(exc))
            return
        self._refresh_view()
        if removed:
            self._set_status(f"已从 {image} 删除标签：{tag}。")
        else:
            self._set_status(f"{image} 没有标签“{tag}”。")

    def _suggest_tags_for_selection(self) -> None:
        image = self._selected_image()
        if image is None:
            self._show_error("请先在列表中选中一张图片。")
            return
        current = next(
            (
                tags
                for _index, name, tags in self._displayed_entries
                if name == image
            ),
            [],
        )
        self._set_status("正在请求 AI 标签建议…")
        self.root.update_idletasks()
        try:
            suggestions = self._tag_suggester(image, list(current))
        except ToolError as exc:
            self._show_error(f"AI 建议暂不可用：{exc}")
            return
        if not suggestions:
            self._set_status("AI 没有给出可用的新标签，未修改标签。")
            return

        chosen = self._confirm_ai_tags(image, list(suggestions))
        if chosen is None:
            self._set_status("已取消 AI 标签建议，未修改标签。")
            return
        tags = [tag for tag in suggestions if tag in chosen]
        if not tags:
            self._set_status("未选择任何 AI 建议标签，未修改标签。")
            return
        try:
            image, added, skipped = self.tool.add_tags(image, tags)
        except ToolError as exc:
            self._show_error(str(exc))
            return
        self._refresh_view()
        if added:
            message = f"已为 {image} 添加 AI 建议标签：{'、'.join(added)}。"
            if skipped:
                message += f" 已存在并忽略：{'、'.join(skipped)}。"
        else:
            message = f"{image} 已经具有这些标签，没有重复添加。"
        self._set_status(message)

    def _confirm_ai_tags_dialog(self, image: str, tags: list[str]) -> list[str] | None:
        dialog = tk.Toplevel(self.root)
        dialog.title("AI 标签建议")
        dialog.transient(self.root)
        dialog.resizable(False, False)
        body = ttk.Frame(dialog, padding=self._px(14))
        body.pack(fill="both", expand=True)
        ttk.Label(
            body,
            text=f"为“{image}”选择要添加的标签（确认后才会写入）：",
            wraplength=self._px(360),
        ).pack(anchor="w", pady=(0, self._px(8)))
        choices: list[tuple[str, tk.BooleanVar]] = []
        for tag in tags:
            selected = tk.BooleanVar(value=True)
            ttk.Checkbutton(body, text=tag, variable=selected).pack(
                anchor="w", pady=self._px(3)
            )
            choices.append((tag, selected))
        chosen: list[str] | None = None
        buttons = ttk.Frame(body)
        buttons.pack(anchor="e", pady=(self._px(10), 0))

        def confirm() -> None:
            nonlocal chosen
            chosen = [tag for tag, selected in choices if selected.get()]
            dialog.destroy()

        ttk.Button(buttons, text="确认添加", command=confirm).pack(side="left")
        ttk.Button(buttons, text="取消", command=dialog.destroy).pack(
            side="left", padx=(self._px(8), 0)
        )
        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
        dialog.grab_set()
        dialog.focus_set()
        self.root.wait_window(dialog)
        return chosen

    # ---------- 切换与定时 ----------

    def _perform_switch(
        self, tags: list[str], match: str, *, automatic: bool
    ) -> bool:
        try:
            outcome = self.tool.switch_once(tags, match)
        except ToolError as exc:
            if automatic:
                message = f"自动切换失败，下个周期重试：{exc}"
                self._set_status(message)
            else:
                self._show_error(f"切换失败：{exc}")
            return False
        self._refresh_view()
        message = f"已切换壁纸：{outcome.wallpaper}"
        if outcome.skipped:
            message += f"；已跳过 {len(outcome.skipped)} 张无法设置的图片"
        self._set_status(message + "。")
        return True

    def _switch_now(self) -> None:
        if self._auto_running:
            return
        if self._saved_config is None:
            self._show_error("请先点击“选择文件夹…”设置壁纸文件夹。")
            return
        self._perform_switch(
            self._filter_tags, self._filter_match, automatic=False
        )

    def _set_auto_controls_state(self) -> None:
        normal_state = "disabled" if self._auto_running else "normal"
        for widget in (
            self.folder_button,
            self.interval_entry,
            self.save_button,
            self.switch_button,
            self.filter_entry,
            self.filter_button,
            self.clear_filter_button,
        ):
            widget.configure(state=normal_state)
        self.match_box.configure(
            state="disabled" if self._auto_running else "readonly"
        )
        self.start_button.configure(state=normal_state)
        self.stop_button.configure(
            state="normal" if self._auto_running else "disabled"
        )
        self._update_tag_buttons()

    def _start_auto(self) -> None:
        if self._auto_running:
            return
        if not self._save_interval():
            return
        if not self._displayed_entries:
            if self._displayed_total == 0:
                message = "壁纸目录中没有可切换的图片，请换一个文件夹。"
            else:
                message = "当前标签筛选下没有壁纸，请调整或清除筛选后再开始。"
            self._show_error(message)
            return
        assert self._saved_config is not None
        self._auto_running = True
        self._auto_interval = self._saved_config.interval_seconds
        self._auto_tags = list(self._filter_tags)
        self._auto_match = self._filter_match
        self._auto_remaining = float(self._auto_interval)
        self._auto_last_check = self._auto_clock()
        self._auto_paused = not self._desktop_hidden_now()
        self._set_auto_controls_state()
        self.auto_status_var.set(self._auto_status_text())
        if self._auto_paused:
            self._set_status(
                "自动切换已开始；当前能看到桌面，计时暂停。"
                "切到最大化或全屏窗口后继续。"
            )
        else:
            self._set_status(
                f"自动切换已开始，{format_duration(self._auto_interval)}后进行第一次切换。"
            )
        self._schedule_auto()

    def _desktop_hidden_now(self) -> bool:
        """检测失败时按“桌面可见”处理，避免在用户眼前突然换壁纸。"""
        try:
            return bool(self._desktop_hidden())
        except Exception:
            return False

    def _auto_status_text(self) -> str:
        if self._auto_paused:
            return "自动切换中 · 桌面可见，计时暂停"
        return f"自动切换中 · 每 {format_duration(self._auto_interval)} 一次"

    def _next_auto_delay_ms(self) -> int:
        if self._auto_paused:
            return AUTO_POLL_INTERVAL_MS
        return max(
            1,
            min(AUTO_POLL_INTERVAL_MS, int(self._auto_remaining * 1000)),
        )

    def _schedule_auto(self) -> None:
        if not self._auto_running:
            return
        try:
            self._auto_after_id = self.root.after(
                self._next_auto_delay_ms(), self._auto_tick
            )
        except tk.TclError:
            self._auto_running = False
            self._auto_after_id = None
            self._auto_paused = False
            self.auto_status_var.set("自动切换未启动")
            self._set_auto_controls_state()
            self._set_status("窗口不可用，自动切换未启动。")

    def _auto_tick(self) -> None:
        self._auto_after_id = None
        if not self._auto_running:
            return
        now = self._auto_clock()
        elapsed = max(0.0, now - self._auto_last_check)
        self._auto_last_check = now
        hidden = self._desktop_hidden_now()
        was_paused = self._auto_paused

        if not hidden:
            if not was_paused:
                self._auto_paused = True
                self.auto_status_var.set(self._auto_status_text())
                self._set_status(
                    "检测到桌面可见，自动切换计时已暂停；"
                    "切到最大化或全屏窗口后继续。"
                )
            self._schedule_auto()
            return

        if was_paused:
            # 暂停期间的时间不计入倒计时；从确认桌面被遮住的这一刻继续。
            self._auto_paused = False
            self.auto_status_var.set(self._auto_status_text())
            self._set_status("桌面已被遮住，自动切换计时继续。")
        else:
            self._auto_remaining = max(0.0, self._auto_remaining - elapsed)

        if self._auto_remaining <= 0.0:
            # 到点切换前再确认一次，避免用户恰好切回桌面时看到壁纸突变。
            if not self._desktop_hidden_now():
                self._auto_paused = True
                self.auto_status_var.set(self._auto_status_text())
                self._set_status(
                    "检测到桌面可见，自动切换计时已暂停；"
                    "切到最大化或全屏窗口后继续。"
                )
                self._schedule_auto()
                return
            self._perform_switch(self._auto_tags, self._auto_match, automatic=True)
            self._auto_remaining = float(self._auto_interval)
            self._auto_last_check = self._auto_clock()

        if self._auto_running:
            self._schedule_auto()

    def _stop_auto(self) -> None:
        if not self._auto_running:
            return
        self._auto_running = False
        self._auto_paused = False
        self._auto_remaining = 0.0
        after_id = self._auto_after_id
        self._auto_after_id = None
        if after_id is not None:
            try:
                self.root.after_cancel(after_id)
            except tk.TclError:
                pass
        self.auto_status_var.set("自动切换未启动")
        self._set_auto_controls_state()
        self._set_status("自动切换已停止。")

    def close(self) -> None:
        self._auto_running = False
        self._auto_paused = False
        after_id = self._auto_after_id
        self._auto_after_id = None
        if after_id is not None:
            try:
                self.root.after_cancel(after_id)
            except tk.TclError:
                pass
        self.root.destroy()


def main() -> int:
    enable_windows_dpi_awareness()
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        print(f"无法启动图形界面：{exc}", file=sys.stderr)
        return 1
    try:
        WallpaperApp(root)
        root.mainloop()
    except ToolError as exc:
        messagebox.showerror("轻壁纸", str(exc), parent=root)
        try:
            root.destroy()
        except tk.TclError:
            pass
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
