# -*- coding: utf-8 -*-
"""贴图钉住窗口（Snipaste 风格：无边框置顶、拖动、滚轮缩放、双击关闭）"""
import tkinter as tk
from tkinter import filedialog, messagebox
from PIL import Image

from .config import SHOT_DIR
from .editor import copy_image_to_clipboard, stamp_name
from .overlay import to_photo


class PinWindow:
    def __init__(self, master, image: Image.Image):
        self.master = master
        self.img = image.convert("RGB")
        self.scale = min(1.0, (master.winfo_screenwidth() * 0.55) / self.img.width,
                         (master.winfo_screenheight() * 0.6) / self.img.height)
        self.alpha = 1.0
        self.photo = None
        self.drag = None

        self.win = tk.Toplevel(master)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg="#0f172a", highlightthickness=1, highlightbackground="#3b82f6")
        self.canvas = tk.Canvas(self.win, bd=0, highlightthickness=0, bg="#0f172a", cursor="fleur")
        self.canvas.pack(fill="both", expand=True)

        sw, sh = master.winfo_screenwidth(), master.winfo_screenheight()
        w, h = round(self.img.width * self.scale), round(self.img.height * self.scale)
        self.win.geometry(f"{w}x{h}+{(sw - w)//2}+{(sh - h)//2}")
        self._render()

        self.canvas.bind("<Button-1>", self._on_down)
        self.canvas.bind("<B1-Motion>", self._on_move)
        self.canvas.bind("<Double-1>", lambda _=None: self.close())
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<Button-3>", self._on_menu)
        self.win.bind("<Escape>", lambda _=None: self.close())

    def _render(self):
        w = max(1, round(self.img.width * self.scale))
        h = max(1, round(self.img.height * self.scale))
        shown = self.img if self.scale == 1 else self.img.resize((w, h), Image.Resampling.LANCZOS)
        self.photo = to_photo(shown, self.master)
        self.win.geometry(f"{w}x{h}")
        self.canvas.config(width=w, height=h)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self.photo)
        self.win.attributes("-alpha", self.alpha)

    def _on_down(self, e):
        self.drag = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())

    def _on_move(self, e):
        if self.drag:
            self.win.geometry(f"+{e.x_root - self.drag[0]}+{e.y_root - self.drag[1]}")

    def _on_wheel(self, e):
        if e.state & 0x0004:  # Ctrl + 滚轮调透明度
            self.alpha = max(0.25, min(1.0, self.alpha + (0.08 if e.delta > 0 else -0.08)))
            self.win.attributes("-alpha", self.alpha)
            return
        self.scale = max(0.15, min(3.0, self.scale * (1.1 if e.delta > 0 else 1 / 1.1)))
        self._render()

    def _on_menu(self, e):
        menu = tk.Menu(self.win, tearoff=0)
        menu.add_command(label="复制图片", command=self.copy)
        menu.add_command(label="保存为文件…", command=self.save)
        menu.add_separator()
        menu.add_command(label="关闭贴图", command=self.close)
        menu.tk_popup(e.x_root, e.y_root)

    def copy(self):
        copy_image_to_clipboard(self.img)

    def save(self):
        path = filedialog.asksaveasfilename(parent=self.win, defaultextension=".png",
                                            initialdir=str(SHOT_DIR), initialfile=stamp_name("png"),
                                            filetypes=[("PNG 图片", "*.png"), ("JPEG 图片", "*.jpg")])
        if path:
            self.img.save(path, "JPEG", quality=92) if path.lower().endswith((".jpg", ".jpeg")) else self.img.save(path, "PNG")

    def close(self):
        try:
            self.win.destroy()
        except Exception:
            pass
