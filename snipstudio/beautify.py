# -*- coding: utf-8 -*-
"""一键美化导出：圆角、柔和阴影、渐变背景、可调边距，实时预览后可复制 / 保存 / 贴图"""
import tkinter as tk
from datetime import datetime
from tkinter import filedialog

from PIL import Image, ImageDraw, ImageFilter

from .config import SHOT_DIR
from .editor import copy_image_to_clipboard
from .overlay import to_photo

# 名称, 背景类型, 起色, 止色, 推荐参数
PRESETS = [
    ("简约白", "solid", (241, 245, 249), (241, 245, 249),
     dict(radius=18, padding=56, shadow=55, blur=26)),
    ("深色", "solid", (15, 23, 42), (15, 23, 42),
     dict(radius=18, padding=56, shadow=70, blur=28)),
    ("蓝紫", "gradient", (224, 231, 255), (237, 220, 254),
     dict(radius=22, padding=64, shadow=60, blur=30)),
    ("暖阳", "gradient", (254, 243, 199), (252, 214, 235),
     dict(radius=22, padding=64, shadow=55, blur=28)),
    ("青蓝", "gradient", (207, 250, 254), (219, 234, 254),
     dict(radius=20, padding=60, shadow=55, blur=26)),
    ("透明", "transparent", (0, 0, 0), (0, 0, 0),
     dict(radius=18, padding=48, shadow=45, blur=24)),
]


def rounded_mask(size, radius, ss=3):
    """超采样抗锯齿圆角遮罩"""
    w, h = size
    W, H = w * ss, h * ss
    m = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(m)
    r = max(0, min(radius * ss, min(W, H) // 2))
    try:
        d.rounded_rectangle((0, 0, W - 1, H - 1), radius=r, fill=255)
    except (AttributeError, TypeError):
        d.rectangle((r, 0, W - 1 - r, H - 1), fill=255)
        d.rectangle((0, r, W - 1, H - 1 - r), fill=255)
        for x, y in ((0, 0), (W - 2 * r, 0), (0, H - 2 * r), (W - 2 * r, H - 2 * r)):
            d.pieslice((x, y, x + 2 * r, y + 2 * r), 0, 360, fill=255)
    return m.resize((w, h), Image.Resampling.LANCZOS)


def ring_mask(size, radius, width=2, ss=3):
    """图片边缘的细描边遮罩"""
    w, h = size
    W, H = w * ss, h * ss
    m = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(m)
    r = max(0, min(radius * ss, min(W, H) // 2))
    try:
        d.rounded_rectangle((0, 0, W - 1, H - 1), radius=r, outline=255, width=max(1, width * ss))
    except (AttributeError, TypeError):
        pass
    return m.resize((w, h), Image.Resampling.LANCZOS)


def gradient_bg(size, c0, c1):
    """对角渐变：先用小图逐像素算，再平滑放大，避免逐像素处理大图"""
    w, h = max(1, size[0]), max(1, size[1])
    sw, sh = min(w, 192), min(h, 192)
    small = Image.new("RGB", (sw, sh))
    px = small.load()
    for y in range(sh):
        fy = y / max(1, sh - 1)
        for x in range(sw):
            t = 0.5 * (x / max(1, sw - 1) + fy)
            px[x, y] = tuple(int(c0[i] + (c1[i] - c0[i]) * t) for i in range(3))
    return small.resize((w, h), Image.Resampling.BICUBIC).convert("RGBA")


def render_beautified(img: Image.Image, *, radius=18, padding=56, shadow=55, blur=26,
                      bg_kind="solid", c0=(241, 245, 249), c1=(241, 245, 249),
                      out_scale=1.0, edge=True) -> Image.Image:
    """把截图渲染成带圆角 / 阴影 / 背景留白的成片，返回 RGBA"""
    src = img.convert("RGBA")
    if out_scale != 1.0:
        nw = max(1, round(src.width * out_scale))
        nh = max(1, round(src.height * out_scale))
        src = src.resize((nw, nh), Image.Resampling.LANCZOS)
    w, h = src.size
    radius = max(0, min(int(radius), min(w, h) // 2))
    blur = max(0, int(blur))
    shadow = max(0, min(100, int(shadow)))
    off_y = max(0, round(blur * 0.35))
    # 留白至少要放得下柔和阴影，避免阴影被裁切
    extra = max(int(padding), blur + off_y + 8)
    cw, ch = w + 2 * extra, h + 2 * extra
    x, y = extra, extra

    if bg_kind == "transparent":
        canvas = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    elif bg_kind == "gradient":
        canvas = gradient_bg((cw, ch), c0, c1)
    else:
        canvas = Image.new("RGBA", (cw, ch), tuple(c0) + (255,))

    if shadow > 0:
        sm = rounded_mask((w, h), radius)
        sh = Image.new("L", (cw, ch), 0)
        sh.paste(sm, (x, y + off_y))
        if blur > 0:
            sh = sh.filter(ImageFilter.GaussianBlur(blur))
        if shadow != 100:
            sh = sh.point(lambda v: v * shadow // 100)
        sh_layer = Image.new("RGBA", (cw, ch), (15, 23, 42, 0))
        sh_layer.putalpha(sh)
        canvas = Image.alpha_composite(canvas, sh_layer)

    mask = rounded_mask((w, h), radius)
    canvas.paste(src, (x, y), mask)
    if edge:
        ring = ring_mask((w, h), radius, 2)
        edge_layer = Image.new("RGBA", (w, h), (255, 255, 255, 0))
        edge_layer.putalpha(ring.point(lambda v: v * 150 // 255))
        layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        layer.paste(edge_layer, (x, y))
        canvas = Image.alpha_composite(canvas, layer)
    return canvas


def beauty_name(title=""):
    from .editor import stamp_name
    name = stamp_name("png", title)
    return name.replace("SnipStudio-", "SnipStudio-美化-", 1)


class BeautifyWindow:
    """实时预览的一键美化窗口"""

    def __init__(self, master, image: Image.Image, on_pin=None, on_history=None,
                 source_title="", on_closed=None):
        self.master = master
        self.src = image.convert("RGB")
        self.on_pin = on_pin
        self.on_history = on_history
        self.source_title = source_title
        self.on_closed = on_closed
        self._preview_img = None
        self._photo = None
        self._job = None
        # 预览用的降采样工作图，保证拖滑块不卡
        self.work = self.src.copy()
        if self.work.width > 900:
            nh = round(self.work.height * 900 / self.work.width)
            self.work = self.work.resize((900, max(1, nh)), Image.Resampling.LANCZOS)

        self.win = tk.Toplevel(master)
        self.win.title("SnipStudio · 一键美化")
        self.win.attributes("-topmost", True)
        self.win.configure(bg="#f1f5f9")
        sw, sh = master.winfo_screenwidth(), master.winfo_screenheight()
        ww, wh = min(sw - 60, 1000), min(sh - 60, 700)
        self.win.geometry(f"{ww}x{wh}+{(sw - ww)//2}+{(sh - wh)//2}")
        self.win.minsize(860, 580)
        self.win.protocol("WM_DELETE_WINDOW", self.close)

        self._build_ui()
        self.win.update()
        self._schedule_preview()

    def _build_ui(self):
        top = tk.Frame(self.win, bg="#111827", height=52)
        top.pack(fill="x", side="top")
        top.pack_propagate(False)
        tk.Label(top, text="◆  SnipStudio · 一键美化", bg="#111827", fg="#ffffff",
                 font=("Microsoft YaHei UI", 11, "bold")).pack(side="left", padx=14)
        self.size_var = tk.StringVar()
        tk.Label(top, textvariable=self.size_var, bg="#111827", fg="#94a3b8",
                 font=("Microsoft YaHei UI", 9)).pack(side="left")

        def tbtn(text, cmd, primary=False, width=7):
            b = tk.Button(top, text=text, command=cmd, relief="flat", width=width,
                          bg="#2563eb" if primary else "#1f2937",
                          fg="#ffffff" if primary else "#cbd5e1",
                          activebackground="#1d4ed8" if primary else "#334155",
                          activeforeground="#ffffff", bd=0, pady=5,
                          font=("Microsoft YaHei UI", 9), cursor="hand2")
            b.pack(side="right", padx=3, pady=9)
            return b

        tbtn("关闭", self.close)
        tbtn("贴图", self.pin, primary=True)
        tbtn("保存", self.save)
        tbtn("复制", self.copy)

        body = tk.Frame(self.win, bg="#f1f5f9")
        body.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(body, bg="#e9eef5", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, side="left", padx=(8, 0), pady=8)
        self.canvas.bind("<Configure>", lambda _=None: self._show_preview())

        right = tk.Frame(body, bg="#ffffff", width=226)
        right.pack(fill="y", side="right")
        right.pack_propagate(False)

        tk.Label(right, text="风格预设", bg="#ffffff", fg="#334155", anchor="w",
                 font=("Microsoft YaHei UI", 9, "bold")).pack(fill="x", padx=12, pady=(14, 6))
        pf = tk.Frame(right, bg="#ffffff")
        pf.pack(fill="x", padx=10)
        self.preset_buttons = {}
        for i, (name, kind, c0, c1, params) in enumerate(PRESETS):
            b = tk.Button(pf, text=name, relief="flat", bd=0, cursor="hand2",
                          font=("Microsoft YaHei UI", 9), width=8, pady=5,
                          command=lambda n=name: self.apply_preset(n))
            b.grid(row=i // 3, column=i % 3, padx=2, pady=2)
            self.preset_buttons[name] = b
        self.preset_name = "简约白"
        self.preset_info = {p[0]: (p[1], p[2], p[3], p[4]) for p in PRESETS}

        self.v_radius = tk.IntVar(value=18)
        self.v_padding = tk.IntVar(value=56)
        self.v_shadow = tk.IntVar(value=55)
        self.v_blur = tk.IntVar(value=26)
        self.v_scale = tk.IntVar(value=100)
        self.v_edge = tk.BooleanVar(value=True)
        self._slider(right, "圆角", self.v_radius, 0, 60, "px")
        self._slider(right, "背景留白", self.v_padding, 8, 120, "px")
        self._slider(right, "阴影浓度", self.v_shadow, 0, 100, "%")
        self._slider(right, "阴影柔和度", self.v_blur, 0, 60, "px")
        self._slider(right, "输出大小", self.v_scale, 40, 100, "%")
        tk.Checkbutton(right, text="加 1 圈细边框", variable=self.v_edge, bg="#ffffff",
                       anchor="w", font=("Microsoft YaHei UI", 9),
                       command=self._schedule_preview).pack(fill="x", padx=10, pady=(4, 2))
        tk.Label(right, text="参数可随手调，预览实时刷新。\n保存 / 复制 / 贴图输出的都是全尺寸成片。",
                 bg="#ffffff", fg="#94a3b8", justify="left", anchor="w",
                 font=("Microsoft YaHei UI", 8)).pack(fill="x", padx=12, pady=(10, 4))
        self.status_var = tk.StringVar()
        tk.Label(right, textvariable=self.status_var, bg="#ffffff", fg="#64748b",
                 justify="left", anchor="w", wraplength=200,
                 font=("Microsoft YaHei UI", 8)).pack(fill="x", padx=12, pady=(0, 8))

    def _slider(self, parent, label, var, lo, hi, unit):
        row = tk.Frame(parent, bg="#ffffff")
        row.pack(fill="x", padx=12, pady=(7, 0))
        tk.Label(row, text=label, bg="#ffffff", fg="#334155",
                 font=("Microsoft YaHei UI", 9)).pack(side="left")
        tk.Label(row, textvariable=var, bg="#ffffff", fg="#2563eb",
                 font=("Microsoft YaHei UI", 9, "bold")).pack(side="right")
        s = tk.Scale(parent, from_=lo, to=hi, variable=var, orient="horizontal", showvalue=False,
                     bg="#ffffff", troughcolor="#e2e8f0", activebackground="#2563eb",
                     highlightthickness=0, bd=0, length=196, sliderlength=12,
                     command=lambda *_: self._schedule_preview())
        s.pack(fill="x", padx=8)

    def apply_preset(self, name):
        self.preset_name = name
        _, _, _, params = self.preset_info[name]
        for key, var in (("radius", self.v_radius), ("padding", self.v_padding),
                        ("shadow", self.v_shadow), ("blur", self.v_blur)):
            var.set(params[key])
        for n, b in self.preset_buttons.items():
            on = n == name
            b.config(bg="#2563eb" if on else "#f1f5f9", fg="#ffffff" if on else "#475569",
                     font=("Microsoft YaHei UI", 9, "bold" if on else "normal"))
        self._schedule_preview()

    def _options(self):
        kind, c0, c1, _ = self.preset_info[self.preset_name]
        return dict(radius=self.v_radius.get(), padding=self.v_padding.get(),
                    shadow=self.v_shadow.get(), blur=self.v_blur.get(),
                    bg_kind=kind, c0=c0, c1=c1, out_scale=self.v_scale.get() / 100.0,
                    edge=self.v_edge.get())

    def _schedule_preview(self):
        if self._job:
            try:
                self.win.after_cancel(self._job)
            except Exception:
                pass
        self._job = self.win.after(90, self._render_preview)

    def _render_preview(self):
        self._job = None
        try:
            self._preview_img = render_beautified(self.work, **self._options())
        except Exception as e:
            self.status_var.set("预览失败：" + str(e))
            return
        self._show_preview()
        full = render_size(self.src.size, self._options())
        self.size_var.set(f"成片约 {full[0]} × {full[1]} px")
        self.status_var.set(f"预览为缩略图，实际导出 {full[0]} × {full[1]} px。\n背景：{self.preset_name}")

    def _show_preview(self):
        if self._preview_img is None:
            return
        cw = max(50, self.canvas.winfo_width())
        ch = max(50, self.canvas.winfo_height())
        img = self._preview_img.convert("RGB")
        k = min(1.0, (cw - 32) / img.width, (ch - 32) / img.height)
        shown = img if k >= 0.999 else img.resize((max(1, round(img.width * k)),
                                                    max(1, round(img.height * k))),
                                                   Image.Resampling.LANCZOS)
        # 预览区用棋盘格底，透明背景可见
        bg = checker((cw, ch))
        bg.paste(shown, ((cw - shown.width) // 2, (ch - shown.height) // 2))
        self._photo = to_photo(bg, self.master)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self._photo)

    def _export(self):
        return render_beautified(self.src, **self._options())

    def copy(self):
        ok = copy_image_to_clipboard(self._export().convert("RGB"))
        self.status_var.set("已复制成片到剪贴板，可直接粘贴" if ok else "复制失败，请改用「保存」")

    def save(self):
        path = filedialog.asksaveasfilename(
            parent=self.win, defaultextension=".png", initialdir=str(SHOT_DIR),
            initialfile=beauty_name(self.source_title),
            filetypes=[("PNG 图片", "*.png")]
        )
        if not path:
            return
        self._export().save(path, "PNG")
        self.status_var.set("已保存：" + path.split("/")[-1].split("\\")[-1])
        if self.on_history:
            self.on_history()

    def pin(self):
        if self.on_pin:
            self.on_pin(self._export().convert("RGB"))
            self.status_var.set("已贴图到桌面，可拖动 / 滚轮缩放 / 双击关闭")

    def close(self):
        if self._job:
            try:
                self.win.after_cancel(self._job)
            except Exception:
                pass
        try:
            self.win.destroy()
        except Exception:
            pass
        if self.on_closed:
            self.on_closed()


def render_size(src_size, opt):
    """不渲染大图也能预估成片尺寸"""
    w = max(1, round(src_size[0] * opt["out_scale"]))
    h = max(1, round(src_size[1] * opt["out_scale"]))
    blur = max(0, int(opt["blur"]))
    extra = max(int(opt["padding"]), blur + round(blur * 0.35) + 8)
    return (w + 2 * extra, h + 2 * extra)


def checker(size, cell=12):
    """预览用的浅色棋盘格，用来表示透明区域"""
    w, h = size
    img = Image.new("RGB", (w, h), (233, 238, 245))
    d = ImageDraw.Draw(img)
    for y in range(0, h, cell):
        for x in range(0, w, cell):
            if (x // cell + y // cell) % 2:
                d.rectangle((x, y, min(x + cell, w), min(y + cell, h)), fill=(220, 228, 239))
    return img
