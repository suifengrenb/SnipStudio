# -*- coding: utf-8 -*-
"""本地截图历史窗口：缩略图网格、重新编辑、复制、贴图、软删除、打开文件夹"""
import subprocess
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox

from PIL import Image

from .config import SHOT_DIR
from .editor import copy_image_to_clipboard
from .overlay import to_photo

TRASH_DIR = SHOT_DIR / ".已删除"
CELL_W = 196
THUMB = (176, 108)


def list_shots():
    """按修改时间倒序列出输出目录里的截图"""
    seen, out = set(), []
    for pat in ("*.png", "*.jpg", "*.jpeg"):
        for p in SHOT_DIR.glob(pat):
            key = str(p).lower()
            if key in seen:
                continue
            seen.add(key)
            out.append(p)
    out.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return out


def soft_delete(path: Path):
    """不彻底删除：移入隐藏的「.已删除」目录，随时可自行取回"""
    TRASH_DIR.mkdir(parents=True, exist_ok=True)
    target = TRASH_DIR / path.name
    i = 1
    while target.exists():
        target = TRASH_DIR / f"{path.stem}-{i}{path.suffix}"
        i += 1
    path.rename(target)
    return target


class HistoryWindow:
    def __init__(self, master, on_open_editor=None, on_pin=None, on_tip=None, on_closed=None):
        self.master = master
        self.on_open_editor = on_open_editor
        self.on_pin = on_pin
        self.on_tip = on_tip
        self.on_closed = on_closed
        self.files = []
        self.thumbs = []
        self.cells = []
        self.selected = None
        self.cols = 0
        self.query = tk.StringVar()
        self.query.trace_add("write", lambda *_: self.rebuild())

        self.win = tk.Toplevel(master)
        self.win.title("SnipStudio · 截图历史")
        self.win.attributes("-topmost", True)
        self.win.configure(bg="#f1f5f9")
        sw, sh = master.winfo_screenwidth(), master.winfo_screenheight()
        ww, wh = min(sw - 80, 940), min(sh - 80, 680)
        self.win.geometry(f"{ww}x{wh}+{(sw - ww)//2}+{(sh - wh)//2}")
        self.win.minsize(680, 460)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self._build_ui()
        self.win.update()
        self.rebuild()

    def _build_ui(self):
        top = tk.Frame(self.win, bg="#111827", height=52)
        top.pack(fill="x", side="top")
        top.pack_propagate(False)
        tk.Label(top, text="◆  SnipStudio · 截图历史", bg="#111827", fg="#ffffff",
                 font=("Microsoft YaHei UI", 11, "bold")).pack(side="left", padx=14)
        self.count_var = tk.StringVar()
        tk.Label(top, textvariable=self.count_var, bg="#111827", fg="#94a3b8",
                 font=("Microsoft YaHei UI", 9)).pack(side="left")

        def tbtn(text, cmd, primary=False, width=9):
            b = tk.Button(top, text=text, command=cmd, relief="flat", width=width,
                          bg="#2563eb" if primary else "#1f2937",
                          fg="#ffffff" if primary else "#cbd5e1",
                          activebackground="#1d4ed8" if primary else "#334155",
                          activeforeground="#ffffff", bd=0, pady=5,
                          font=("Microsoft YaHei UI", 9), cursor="hand2")
            b.pack(side="right", padx=3, pady=9)
            return b
        tbtn("关闭", self.close)
        tbtn("刷新", self.rebuild, primary=True)
        tbtn("打开文件夹", self.open_folder, width=11)

        bar = tk.Frame(self.win, bg="#ffffff", height=38)
        bar.pack(fill="x")
        bar.pack_propagate(False)
        tk.Label(bar, text="查找", bg="#ffffff", fg="#64748b",
                 font=("Microsoft YaHei UI", 9)).pack(side="left", padx=(14, 6))
        tk.Entry(bar, textvariable=self.query, relief="solid", bd=1, width=32,
                 font=("Microsoft YaHei UI", 9)).pack(side="left", pady=6)
        tk.Label(bar, text="单击选中 · 双击重新编辑 · 右键更多操作", bg="#ffffff", fg="#94a3b8",
                 font=("Microsoft YaHei UI", 8)).pack(side="right", padx=14)

        wrap = tk.Frame(self.win, bg="#f1f5f9")
        wrap.pack(fill="both", expand=True, padx=8, pady=(8, 4))
        self.canvas = tk.Canvas(wrap, bg="#f1f5f9", highlightthickness=0)
        self.vbar = tk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview)
        self.canvas.config(yscrollcommand=self.vbar.set)
        self.vbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.grid = tk.Frame(self.canvas, bg="#f1f5f9")
        self.win_id = self.canvas.create_window((0, 0), window=self.grid, anchor="nw")
        self.grid.bind("<Configure>", lambda _=None: self.canvas.config(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self._on_canvas_resize)
        self.canvas.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        self.canvas.bind("<Button-1>", lambda _=None: self.select(None))
        self.win.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(-1 if e.delta > 0 else 1, "units"))

        footer = tk.Frame(self.win, bg="#ffffff", height=52)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)
        self.info_var = tk.StringVar(value="未选中截图")
        tk.Label(footer, textvariable=self.info_var, bg="#ffffff", fg="#64748b", anchor="w",
                font=("Microsoft YaHei UI", 9)).pack(side="left", padx=14)

        def fbtn(text, cmd, danger=False):
            b = tk.Button(footer, text=text, command=cmd, relief="flat", width=10,
                          bg="#fee2e2" if danger else "#f1f5f9",
                          fg="#b91c1c" if danger else "#334155",
                          font=("Microsoft YaHei UI", 9), cursor="hand2", pady=6)
            b.pack(side="right", padx=4, pady=8)
            return b
        fbtn("移入已删除", self.delete_selected, True)
        fbtn("贴图", self.pin_selected)
        fbtn("复制", self.copy_selected)
        fbtn("重新编辑", self.edit_selected, ).config(bg="#2563eb", fg="#ffffff")

    def _on_canvas_resize(self, e):
        self.canvas.itemconfigure(self.win_id, width=e.width)
        cols = max(1, e.width // CELL_W)
        if cols != self.cols:
            self.cols = cols
            self._layout()

    def rebuild(self):
        self.files = list_shots()
        q = self.query.get().strip().lower()
        if q:
            self.files = [p for p in self.files if q in p.name.lower()]
        self.count_var.set(f"共 {len(self.files)} 张 · 仅本机存储")
        if self.selected not in self.files:
            self.selected = None
        self._layout()

    def _layout(self):
        for c in self.cells:
            c.destroy()
        self.cells.clear()
        self.thumbs.clear()
        if getattr(self, "_empty", None) is not None:
            try:
                self._empty.destroy()
            except Exception:
                pass
            self._empty = None
        if not self.files:
            self._empty = tk.Label(self.grid,
                                   text="还没有截图。按热键截一张，或在编辑器里点「存历史」。\n"
                                        "所有文件只保存在本机输出目录，不会上传。",
                                   bg="#f1f5f9", fg="#94a3b8", justify="left",
                                   font=("Microsoft YaHei UI", 10))
            self._empty.grid(row=0, column=0, padx=24, pady=32)
            self.info_var.set("未选中截图")
            return
        cols = max(1, self.cols or 4)
        for i, path in enumerate(self.files):
            self._cell(path, i // cols, i % cols)
        self._highlight()

    def _cell(self, path, row, col):
        cell = tk.Frame(self.grid, bg="#ffffff", highlightthickness=2,
                        highlightbackground="#e2e8f0", cursor="hand2")
        cell.grid(row=row, column=col, padx=6, pady=6, sticky="n")
        cell._path = path
        self.cells.append(cell)
        try:
            with Image.open(path) as im:
                sz = im.size
                thumb = im.convert("RGB").copy()
            thumb.thumbnail(THUMB, Image.Resampling.LANCZOS)
            photo = to_photo(thumb, self.master)
        except Exception:
            sz = (0, 0)
            photo = to_photo(Image.new("RGB", THUMB, (226, 232, 240)), self.master)
        self.thumbs.append(photo)
        img = tk.Label(cell, image=photo, bg="#f1f5f9", width=THUMB[0], height=THUMB[1],
                       cursor="hand2")
        img.pack(padx=8, pady=(8, 4))
        name = path.name if len(path.name) <= 26 else path.name[:23] + "…"
        nlab = tk.Label(cell, text=name, bg="#ffffff", fg="#334155",
                        font=("Microsoft YaHei UI", 9), width=26, anchor="w", cursor="hand2")
        nlab.pack(padx=8, anchor="w")
        mt = datetime.fromtimestamp(path.stat().st_mtime).strftime("%m-%d %H:%M")
        mlab = tk.Label(cell, text=f"{sz[0]}×{sz[1]}  ·  {mt}", bg="#ffffff", fg="#94a3b8",
                        font=("Microsoft YaHei UI", 8), anchor="w", cursor="hand2")
        mlab.pack(padx=8, pady=(0, 8), anchor="w")
        cell._texts = [nlab, mlab]
        for w in (cell, img, nlab, mlab):
            w.bind("<Button-1>", lambda e, p=path: (e.widget.focus_set(), self.select(p)))
            w.bind("<Double-1>", lambda e, p=path: self._open(p))
            w.bind("<Button-3>", lambda e, p=path: self._menu(e, p))

    def select(self, path):
        self.selected = path
        self._highlight()
        if path is None:
            self.info_var.set("未选中截图")
            return
        try:
            with Image.open(path) as im:
                sz = im.size
            kb = path.stat().st_size / 1024
            self.info_var.set(f"{path.name}  ·  {sz[0]}×{sz[1]} px  ·  {kb:.0f} KB")
        except Exception:
            self.info_var.set(path.name)

    def _highlight(self):
        for c in self.cells:
            on = self.selected is not None and getattr(c, "_path", None) == self.selected
            c.config(highlightbackground="#2563eb" if on else "#e2e8f0",
                     bg="#eff6ff" if on else "#ffffff")
            for w in getattr(c, "_texts", []):
                try:
                    w.config(bg="#eff6ff" if on else "#ffffff")
                except Exception:
                    pass

    def _menu(self, e, path):
        self.select(path)
        menu = tk.Menu(self.win, tearoff=0)
        menu.add_command(label="重新编辑", command=lambda: self._open(path))
        menu.add_command(label="复制到剪贴板", command=lambda: self._copy(path))
        menu.add_command(label="贴图到桌面", command=lambda: self._pin(path))
        menu.add_separator()
        menu.add_command(label="打开所在文件夹", command=self.open_folder)
        menu.add_command(label="移入「.已删除」", command=lambda: self._delete(path))
        menu.tk_popup(e.x_root, e.y_root)

    def _load(self, path):
        with Image.open(path) as im:
            return im.convert("RGB").copy()

    def _open(self, path):
        if self.on_open_editor:
            try:
                self.on_open_editor(self._load(path), "")
            except Exception as ex:
                messagebox.showerror("打开失败", str(ex), parent=self.win)

    def _copy(self, path):
        ok = copy_image_to_clipboard(self._load(path))
        self.info_var.set("已复制到剪贴板" if ok else "复制失败")
        if self.on_tip:
            self.on_tip("已复制历史截图到剪贴板" if ok else "复制失败")

    def _pin(self, path):
        if self.on_pin:
            self.on_pin(self._load(path))

    def _delete(self, path):
        if not messagebox.askyesno(
                "移入已删除", f"把「{path.name}」移入「.已删除」文件夹？\n不会彻底删除，可到输出文件夹自行取回。",
                parent=self.win):
            return
        try:
            soft_delete(path)
        except Exception as ex:
            messagebox.showerror("操作失败", str(ex), parent=self.win)
            return
        self.rebuild()

    def edit_selected(self):
        if self.selected:
            self._open(self.selected)

    def copy_selected(self):
        if self.selected:
            self._copy(self.selected)

    def pin_selected(self):
        if self.selected:
            self._pin(self.selected)

    def delete_selected(self):
        if self.selected:
            self._delete(self.selected)

    def open_folder(self):
        SHOT_DIR.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(["explorer", str(SHOT_DIR)])

    def close(self):
        try:
            self.win.destroy()
        except Exception:
            pass
        if self.on_closed:
            self.on_closed()
