#!/usr/bin/env python3
"""轻壁纸的普通桌面窗口版，使用 Python 标准库 Tkinter。"""

from __future__ import annotations

import re
import shlex
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from wallpaper import (
    DEFAULT_INTERVAL_SECONDS,
    Config,
    ToolError,
    WallpaperTool,
    format_duration,
    parse_duration,
)


MATCH_LABELS = {"all": "同时具备", "any": "具备任意一个"}
LABEL_TO_MATCH = {label: value for value, label in MATCH_LABELS.items()}
BASE_DPI = 96.0
MAX_UI_SCALE = 4.0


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


class WallpaperApp:
    """主窗口。只做界面编排，扫描、标签与切换规则全部复用 wallpaper.py。"""

    def __init__(self, root: tk.Tk, *, tool: WallpaperTool | None = None):
        self.root = root
        self.tool = tool if tool is not None else WallpaperTool()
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
        self.root.title("轻壁纸")
        self.root.geometry(f"{self._px(960)}x{self._px(700)}")
        self.root.minsize(self._px(840), self._px(610))
        style = ttk.Style(self.root)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure(".", font=("Microsoft YaHei UI", 10))
        style.configure("Title.TLabel", font=("Microsoft YaHei UI", 20, "bold"))
        style.configure("Muted.TLabel", foreground="#666666")
        style.configure("Treeview", rowheight=self._px(27))
        style.configure("Treeview.Heading", font=("Microsoft YaHei UI", 10, "bold"))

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
        tree_box.rowconfigure(0, weight=1)

        self.tree = ttk.Treeview(
            tree_box,
            columns=("number", "image", "tags"),
            show="headings",
            selectmode="browse",
            height=6,
        )
        self.tree.heading("number", text="编号")
        self.tree.heading("image", text="图片（相对壁纸文件夹）")
        self.tree.heading("tags", text="标签")
        self.tree.column(
            "number", width=p(62), minwidth=p(54), stretch=False, anchor="center"
        )
        self.tree.column("image", width=p(430), minwidth=p(200), stretch=True)
        self.tree.column("tags", width=p(280), minwidth=p(140), stretch=True)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vertical = ttk.Scrollbar(
            tree_box, orient="vertical", command=self.tree.yview
        )
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal = ttk.Scrollbar(
            tree_box, orient="horizontal", command=self.tree.xview
        )
        horizontal.grid(row=1, column=0, sticky="ew")
        self.tree.configure(
            yscrollcommand=vertical.set, xscrollcommand=horizontal.set
        )
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)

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
        self.remove_tags_button = ttk.Button(
            tag_bar, text="删除标签", command=self._remove_tags_from_selection
        )
        self.remove_tags_button.pack(side="left", padx=(p(6), 0))
        self.tag_entry.bind(
            "<Return>", lambda _event: self._add_tags_to_selection()
        )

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
            return

        self._displayed_entries = entries
        self._displayed_total = total
        for index, image, tags in entries:
            iid = str(index)
            self.tree.insert(
                "",
                "end",
                iid=iid,
                values=(index, image, "、".join(tags) if tags else "—"),
            )
            self._iid_by_image[image] = iid
            self._image_by_iid[iid] = image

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
            self.hint_var.set("")
        elif total == 0:
            self.hint_var.set(
                "这个文件夹里还没有 JPG/JPEG/PNG/BMP 图片，可以放入图片后重新选择文件夹。"
            )
        else:
            self.hint_var.set(
                "没有符合当前标签条件的壁纸，可以调整条件或点击“清除筛选”。"
            )
        self._update_tag_buttons()

    def _update_tag_buttons(self) -> None:
        enabled = not self._auto_running and bool(self.tree.selection())
        state = "normal" if enabled else "disabled"
        for widget in (self.tag_entry, self.add_tags_button, self.remove_tags_button):
            widget.configure(state=state)

    def _on_tree_select(self, _event: tk.Event) -> None:
        self._update_tag_buttons()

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

    def _remove_tags_from_selection(self) -> None:
        image = self._selected_image()
        if image is None:
            self._show_error("请先在列表中选中一张图片。")
            return
        tags = self._tag_field()
        if tags is None:
            return
        try:
            image, removed, missing = self.tool.remove_tags(image, tags)
        except ToolError as exc:
            self._show_error(str(exc))
            return
        self.tag_var.set("")
        self._refresh_view()
        if removed:
            message = f"已从 {image} 删除标签：{'、'.join(removed)}。"
            if missing:
                message += f" 本来就不存在：{'、'.join(missing)}。"
        else:
            message = f"{image} 没有这些标签：{'、'.join(missing)}。"
        self._set_status(message)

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
        self._set_auto_controls_state()
        self.auto_status_var.set(
            f"自动切换中：每 {format_duration(self._auto_interval)} 一次"
        )
        self._set_status(
            f"自动切换已开始，{format_duration(self._auto_interval)}后进行第一次切换。"
        )
        self._schedule_auto()

    def _schedule_auto(self) -> None:
        if not self._auto_running:
            return
        try:
            self._auto_after_id = self.root.after(
                self._auto_interval * 1000, self._auto_tick
            )
        except tk.TclError:
            self._auto_running = False
            self._auto_after_id = None
            self.auto_status_var.set("自动切换未启动")
            self._set_auto_controls_state()
            self._set_status("窗口不可用，自动切换未启动。")

    def _auto_tick(self) -> None:
        self._auto_after_id = None
        if not self._auto_running:
            return
        self._perform_switch(self._auto_tags, self._auto_match, automatic=True)
        if self._auto_running:
            self._schedule_auto()

    def _stop_auto(self) -> None:
        if not self._auto_running:
            return
        self._auto_running = False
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
