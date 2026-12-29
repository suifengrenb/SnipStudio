# -*- coding: utf-8 -*-
"""全屏/多显示器框选遮罩：智能吸附窗口 + 自由拖拽框选"""
import io
import tkinter as tk
from PIL import Image, ImageGrab
import win32api
import win32con
import win32gui


def virtual_bbox():
    x = win32api.GetSystemMetrics(win32con.SM_XVIRTUALSCREEN)
    y = win32api.GetSystemMetrics(win32con.SM_YVIRTUALSCREEN)
    w = win32api.GetSystemMetrics(win32con.SM_CXVIRTUALSCREEN)
    h = win32api.GetSystemMetrics(win32con.SM_CYVIRTUALSCREEN)
    return (x, y, x + w, y + h)


def to_photo(img: Image.Image, master=None):
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return tk.PhotoImage(data=buf.getvalue(), master=master)


def enum_windows(ox, oy, width, height):
    """枚举可见窗口矩形（虚拟屏相对坐标），按面积从小到大"""
    skip_cls = {"Progman", "WorkerW", "Shell_TrayWnd", "TkTopLevel", "SnipStudioMessageWindow"}
    out = []

    def cb(hwnd, _):
        try:
            if not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):
                return
            title = win32gui.GetWindowText(hwnd)
            cls = win32gui.GetClassName(hwnd)
            if cls in skip_cls or "SnipStudio" in title:
                return
            r = win32gui.GetWindowRect(hwnd)
        except Exception:
            return
        x0, y0 = max(0, r[0] - ox), max(0, r[1] - oy)
        x1, y1 = min(width, r[2] - ox), min(height, r[3] - oy)
        if x1 - x0 < 120 or y1 - y0 < 90:
            return
        out.append((x0, y0, x1, y1, title or cls))

    try:
        win32gui.EnumWindows(cb, None)
    except Exception:
        pass
    out.sort(key=lambda w: (w[2] - w[0]) * (w[3] - w[1]))
    return out


def foreground_title():
    """前台窗口标题，用于智能命名（返回空串表示取不到）"""
    try:
        return win32gui.GetWindowText(win32gui.GetForegroundWindow()) or ""
    except Exception:
        return ""


class SelectionOverlay:
    """显示全屏暗化遮罩，框选完成后回调 bbox（屏幕绝对坐标）"""

    def __init__(self, master, callback, title="悬停自动识别窗口 · 单击截窗口 · 拖拽自由框选 · Esc 取消"):
        self.master = master
        self.callback = callback
        self.title = title
        self.origin = virtual_bbox()
        self.ox, self.oy = self.origin[0], self.origin[1]
        self.width = self.origin[2] - self.ox
        self.height = self.origin[3] - self.oy
        self.windows = enum_windows(self.ox, self.oy, self.width, self.height)
        self.snap_rect = None

        self.raw = ImageGrab.grab(bbox=self.origin, all_screens=True).convert("RGB")
        dark = Image.blend(self.raw, Image.new("RGB", self.raw.size, (12, 20, 36)), 0.52)
        self.dark_photo = to_photo(dark, master)
        self.crop_photo = None

        self.win = tk.Toplevel(master)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.geometry(f"{self.width}x{self.height}+{self.ox}+{self.oy}")
        self.win.configure(cursor="crosshair", bg="#0c1424")

        self.canvas = tk.Canvas(self.win, width=self.width, height=self.height,
                                highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.create_image(0, 0, anchor="nw", image=self.dark_photo)

        # 跟随鼠标的十字准星与坐标
        self.cross_h = self.canvas.create_line(0, 0, 0, 0, fill="#93c5fd", dash=(3, 4), state="hidden")
        self.cross_v = self.canvas.create_line(0, 0, 0, 0, fill="#93c5fd", dash=(3, 4), state="hidden")
        self.cross_bg = self.canvas.create_rectangle(0, 0, 0, 0, fill="#0f172a", outline="", state="hidden")
        self.cross_text = self.canvas.create_text(0, 0, text="", fill="#e2e8f0",
                                                 font=("Microsoft YaHei UI", 8), anchor="nw", state="hidden")
        self.cross_items = (self.cross_h, self.cross_v, self.cross_bg, self.cross_text)

        # 智能吸附窗口提示
        self.snap_border = self.canvas.create_rectangle(0, 0, 0, 0, outline="#60a5fa",
                                                         width=3, state="hidden")
        self.snap_label_bg = self.canvas.create_rectangle(0, 0, 0, 0, fill="#2563eb",
                                                          outline="", state="hidden")
        self.snap_label = self.canvas.create_text(0, 0, text="", fill="#ffffff",
                                                  font=("Microsoft YaHei UI", 9),
                                                  anchor="nw", state="hidden")

        self.crop_item = self.canvas.create_image(0, 0, anchor="nw", state="hidden")
        self.border = self.canvas.create_rectangle(0, 0, 0, 0, outline="#3b82f6", width=2, state="hidden")
        self.grid_lines = [self.canvas.create_line(0, 0, 0, 0, fill="#93c5fd", dash=(4, 4), state="hidden")
                           for _ in range(4)]
        self.label_bg = self.canvas.create_rectangle(0, 0, 0, 0, fill="#2563eb", outline="", state="hidden")
        self.label = self.canvas.create_text(0, 0, text="", fill="#ffffff",
                                             font=("Microsoft YaHei UI", 9), anchor="nw", state="hidden")
        self.tip_bg = self.canvas.create_rectangle(0, 0, 0, 0, fill="#0f172a", outline="", state="hidden")
        self.tip = self.canvas.create_text(0, 0, text=title, fill="#e2e8f0",
                                           font=("Microsoft YaHei UI", 10), anchor="center", state="hidden")
        self._draw_tip()

        self.start = None
        self.canvas.bind("<Button-1>", self._on_down)
        self.canvas.bind("<Motion>", self._on_hover)
        self.canvas.bind("<B1-Motion>", self._on_move)
        self.canvas.bind("<ButtonRelease-1>", self._on_up)
        self.canvas.bind("<Escape>", self._on_esc)
        self.win.bind("<Escape>", self._on_esc)
        self.win.focus_force()

    def _draw_tip(self):
        cx = self.width // 2
        tw = min(self.width - 20, len(self.title) * 14 + 40)
        self.canvas.coords(self.tip_bg, cx - tw // 2, 18, cx + tw // 2, 50)
        self.canvas.coords(self.tip, cx, 34)
        self.canvas.itemconfigure(self.tip_bg, state="normal")
        self.canvas.itemconfigure(self.tip, state="normal")

    def _snap_at(self, x, y):
        for w in self.windows:
            if w[0] <= x <= w[2] and w[1] <= y <= w[3]:
                return w
        return None

    def _show_snap(self, w):
        self.snap_rect = w
        x0, y0, x1, y1, name = w
        self.canvas.coords(self.snap_border, x0, y0, x1, y1)
        text = f"窗口：{name[:26]}  ·  单击截取  {x1-x0} × {y1-y0}"
        lx, ly = x0 + 2, max(4, y0 - 26)
        self.canvas.coords(self.snap_label_bg, lx, ly, lx + len(text) * 8 + 14, ly + 22)
        self.canvas.coords(self.snap_label, lx + 7, ly + 3)
        self.canvas.itemconfigure(self.snap_label, text=text)
        for item in (self.snap_border, self.snap_label_bg, self.snap_label):
            self.canvas.itemconfigure(item, state="normal")

    def _hide_snap(self):
        for item in (self.snap_border, self.snap_label_bg, self.snap_label):
            self.canvas.itemconfigure(item, state="hidden")

    def _show_cross(self, x, y):
        self.canvas.coords(self.cross_h, 0, y, self.width, y)
        self.canvas.coords(self.cross_v, x, 0, x, self.height)
        lx = max(0, min(x + 14, self.width - 92))
        ly = max(0, min(y + 14, self.height - 24))
        self.canvas.coords(self.cross_bg, lx, ly, lx + 88, ly + 20)
        self.canvas.coords(self.cross_text, lx + 6, ly + 2)
        self.canvas.itemconfigure(self.cross_text, text=f"{x} , {y}")
        for item in self.cross_items:
            self.canvas.itemconfigure(item, state="normal")

    def _hide_cross(self):
        for item in self.cross_items:
            self.canvas.itemconfigure(item, state="hidden")

    def _on_hover(self, e):
        if self.start is not None:
            self._hide_snap()
            self._hide_cross()
            return
        self._show_cross(e.x, e.y)
        w = self._snap_at(e.x, e.y)
        if w:
            self._show_snap(w)
        else:
            self.snap_rect = None
            self._hide_snap()

    def _on_down(self, e):
        self.start = (e.x, e.y)
        self._hide_snap()
        self._hide_cross()
        self._update(e.x, e.y)

    def _on_move(self, e):
        if self.start:
            self._update(e.x, e.y)

    def _update(self, x, y):
        sx, sy = self.start
        x0 = max(0, min(self.width, min(sx, x)))
        y0 = max(0, min(self.height, min(sy, y)))
        x1 = max(0, min(self.width, max(sx, x)))
        y1 = max(0, min(self.height, max(sy, y)))
        w, h = x1 - x0, y1 - y0
        if w < 1 or h < 1:
            return
        crop = self.raw.crop((x0, y0, x1, y1))
        self.crop_photo = to_photo(crop, self.master)
        self.canvas.itemconfigure(self.crop_item, image=self.crop_photo, state="normal")
        self.canvas.coords(self.crop_item, x0, y0)
        self.canvas.coords(self.border, x0, y0, x1, y1)
        self.canvas.itemconfigure(self.border, state="normal")
        for i, line in enumerate(self.grid_lines):
            if i < 2:
                gx = x0 + w * (i + 1) / 3
                self.canvas.coords(line, gx, y0, gx, y1)
            else:
                gy = y0 + h * (i - 1) / 3
                self.canvas.coords(line, x0, gy, x1, gy)
            self.canvas.itemconfigure(line, state="normal")
        text = f"{w} × {h}"
        lx = min(x0, self.width - 110)
        ly = y0 - 28 if y0 > 34 else y0 + 6
        self.canvas.coords(self.label_bg, lx, ly, lx + 96, ly + 22)
        self.canvas.coords(self.label, lx + 8, ly + 3)
        self.canvas.itemconfigure(self.label, text=text, state="normal")
        self.canvas.itemconfigure(self.label_bg, state="normal")

    def _on_up(self, e):
        if not self.start:
            return
        sx, sy = self.start
        x0 = max(0, min(self.width, min(sx, e.x)))
        y0 = max(0, min(self.height, min(sy, e.y)))
        x1 = max(0, min(self.width, max(sx, e.x)))
        y1 = max(0, min(self.height, max(sy, e.y)))
        self.start = None
        # 单击（未拖动）：采用智能吸附到的窗口矩形
        if x1 - x0 < 10 or y1 - y0 < 10:
            self._hide_selection()
            if self.snap_rect:
                sx0, sy0, sx1, sy1, _ = self.snap_rect
                bbox = (self.ox + sx0, self.oy + sy0, self.ox + sx1, self.oy + sy1)
                self.close()
                self.callback(bbox)
            return
        bbox = (self.ox + x0, self.oy + y0, self.ox + x1, self.oy + y1)
        self.close()
        self.callback(bbox)

    def _hide_selection(self):
        for item in [self.crop_item, self.border, self.label_bg, self.label] + self.grid_lines:
            self.canvas.itemconfigure(item, state="hidden")

    def _on_esc(self, _=None):
        self.close()
        self.callback(None)

    def close(self):
        try:
            self.win.destroy()
        except Exception:
            pass
