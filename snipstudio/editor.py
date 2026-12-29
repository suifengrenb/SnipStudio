# -*- coding: utf-8 -*-
"""截图标注编辑窗口：矢量标注重放、裁剪、马赛克、撤销重做、复制/保存/贴图"""
import io
import math
import tkinter as tk
from tkinter import colorchooser, filedialog, simpledialog, messagebox
from PIL import Image, ImageDraw
import win32clipboard
import win32con

from .config import SHOT_DIR, font_path, load_settings
from .overlay import to_photo

TOOLS = [
    ("select", "⌖", "选择"), ("pen", "✎", "画笔"), ("highlighter", "▰", "荧光笔"),
    ("line", "╱", "直线"), ("arrow", "↗", "箭头"), ("rect", "▭", "矩形"),
    ("ellipse", "◯", "椭圆"), ("text", "T", "文字"), ("number", "①", "序号"),
    ("mosaic", "▦", "马赛克"), ("crop", "✂", "裁剪"), ("eraser", "⌫", "橡皮"),
]
TOOL_KEYS = {
    "v": "select", "b": "pen", "h": "highlighter", "l": "line", "a": "arrow", "r": "rect",
    "o": "ellipse", "t": "text", "n": "number", "m": "mosaic", "c": "crop", "e": "eraser",
}
COLORS = ["#ef4444", "#f97316", "#eab308", "#22c55e", "#3b82f6", "#8b5cf6", "#111827", "#ffffff"]


def rgba(hex_color, alpha=255):
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(alpha))


def draw_arrow_antialiased(img, p0, p1, color, alpha, width):
    """精致箭头：圆头端点 + 细白描边 + 3 倍超采样抗锯齿"""
    ss = 3
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    length = math.hypot(dx, dy)
    if length < 1:
        return
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux
    head_len = max(14, width * 3.8)
    head_half = max(7, width * 2.1)
    back = (p1[0] - head_len * ux, p1[1] - head_len * uy)
    body_end = (back[0] + head_len * 0.30 * ux, back[1] + head_len * 0.30 * uy)
    a = (back[0] + nx * head_half, back[1] + ny * head_half)
    b = (back[0] - nx * head_half, back[1] - ny * head_half)
    pad = head_len + width * 3 + 8
    x0 = max(0, int(min(p0[0], p1[0], a[0], b[0]) - pad))
    y0 = max(0, int(min(p0[1], p1[1], a[1], b[1]) - pad))
    x1 = min(img.width, int(max(p0[0], p1[0], a[0], b[0]) + pad))
    y1 = min(img.height, int(max(p0[1], p1[1], a[1], b[1]) + pad))
    rw, rh = x1 - x0, y1 - y0
    if rw < 2 or rh < 2:
        return

    hi = Image.new("RGBA", (rw * ss, rh * ss), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hi, "RGBA")
    T = lambda p: ((p[0] - x0) * ss, (p[1] - y0) * ss)
    outline = (255, 255, 255, int(alpha * 0.72))
    main = rgba(color, alpha)
    ow, mw = (width + 3) * ss, width * ss

    def circle(center, radius, fill):
        hd.ellipse((center[0] - radius, center[1] - radius,
                    center[0] + radius, center[1] + radius), fill=fill)

    # 外描边：线 + 圆头端点 + 略大的箭头头部
    hd.line([T(p0), T(body_end)], fill=outline, width=ow)
    circle(T(p0), ow / 2, outline)
    circle(T(body_end), ow / 2, outline)
    grow = 1.8
    back2 = (p1[0] - (head_len + grow) * ux, p1[1] - (head_len + grow) * uy)
    hh2 = head_half + grow
    a2 = (back2[0] + nx * hh2, back2[1] + ny * hh2)
    b2 = (back2[0] - nx * hh2, back2[1] - ny * hh2)
    hd.polygon([T(p1), T(a2), T(b2)], fill=outline)
    # 主色：线 + 圆头端点 + 箭头头部
    hd.line([T(p0), T(body_end)], fill=main, width=mw)
    circle(T(p0), mw / 2, main)
    circle(T(body_end), mw / 2, main)
    hd.polygon([T(p1), T(a), T(b)], fill=main)

    small = hi.resize((rw, rh), Image.Resampling.LANCZOS)
    img.paste(small, (x0, y0), small)


def draw_annotation(img: Image.Image, ann: dict, base_img=None):
    pts = ann.get("points") or []
    if not pts:
        return
    op = ann.get("opacity", 1.0)
    color = ann.get("color", "#ef4444")
    width = max(1, int(ann.get("width", 3)))
    draw = ImageDraw.Draw(img, "RGBA")
    alpha = int(255 * op)

    if ann["type"] == "pen":
        if len(pts) >= 2:
            draw.line(pts, fill=rgba(color, alpha), width=width, joint="curve")
        else:
            x, y = pts[0]
            draw.ellipse((x - width / 2, y - width / 2, x + width / 2, y + width / 2), fill=rgba(color, alpha))
    elif ann["type"] == "highlighter":
        if len(pts) >= 2:
            draw.line(pts, fill=rgba(color, 90), width=max(8, width * 4), joint="curve")
    elif ann["type"] == "line" and len(pts) >= 2:
        draw.line([pts[0], pts[-1]], fill=rgba(color, alpha), width=width)
    elif ann["type"] == "arrow" and len(pts) >= 2:
        draw_arrow_antialiased(img, pts[0], pts[-1], color, alpha, width)
    elif ann["type"] in ("rect", "ellipse") and len(pts) >= 2:
        x0, y0 = min(pts[0][0], pts[1][0]), min(pts[0][1], pts[1][1])
        x1, y1 = max(pts[0][0], pts[1][0]), max(pts[0][1], pts[1][1])
        box = (x0, y0, x1, y1)
        if ann.get("fill"):
            fill_c = rgba(color, int(46 * op))
            if ann["type"] == "rect":
                draw.rectangle(box, fill=fill_c)
            else:
                draw.ellipse(box, fill=fill_c)
        if ann["type"] == "rect":
            draw.rectangle(box, outline=rgba(color, alpha), width=width)
        else:
            draw.ellipse(box, outline=rgba(color, alpha), width=width)
    elif ann["type"] == "text":
        x, y = pts[0]
        font = font_path(int(ann.get("font_size", 20)))
        text = ann.get("text", "")
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            draw.text((x + dx, y + dy), text, font=font, fill=(255, 255, 255, 225))
        draw.text((x, y), text, font=font, fill=rgba(color, alpha))
    elif ann["type"] == "number":
        x, y = pts[0]
        r = max(13, int(ann.get("font_size", 20)) * 0.78)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=rgba(color, alpha), outline=(255, 255, 255, 230), width=2)
        font = font_path(int(r * 1.05))
        label = str(ann.get("value", 1))
        bbox = draw.textbbox((0, 0), label, font=font)
        draw.text((x - (bbox[2] - bbox[0]) / 2, y - (bbox[3] - bbox[1]) / 2 - bbox[1]),
                  label, font=font, fill=(255, 255, 255, 255))
    elif ann["type"] == "mosaic":
        bs = max(4, int(ann.get("block_size", 10)))
        if ann.get("rect_mode") and len(pts) >= 2:
            # Shift + 拖拽：整块矩形打码
            x0 = max(0, int(min(pts[0][0], pts[1][0])))
            y0 = max(0, int(min(pts[0][1], pts[1][1])))
            x1 = min(img.width, int(max(pts[0][0], pts[1][0])))
            y1 = min(img.height, int(max(pts[0][1], pts[1][1])))
            w, h = x1 - x0, y1 - y0
            if w > 2 and h > 2:
                small = img.crop((x0, y0, x1, y1)).resize(
                    (max(1, w // bs), max(1, h // bs)), Image.Resampling.BOX)
                img.paste(small.resize((w, h), Image.Resampling.NEAREST), (x0, y0))
        else:
            # 自由打码：沿鼠标路径用圆形笔刷逐点像素化，形状随意
            radius = max(4, int(ann.get("brush", 28))) / 2
            for px, py in pts:
                x0, y0 = max(0, int(px - radius)), max(0, int(py - radius))
                x1, y1 = min(img.width, int(px + radius)), min(img.height, int(py + radius))
                w, h = x1 - x0, y1 - y0
                if w <= 2 or h <= 2:
                    continue
                small = img.crop((x0, y0, x1, y1)).resize(
                    (max(1, w // bs), max(1, h // bs)), Image.Resampling.BOX)
                tile = small.resize((w, h), Image.Resampling.NEAREST)
                mask = Image.new("L", (w, h), 0)
                ImageDraw.Draw(mask).ellipse((0, 0, w - 1, h - 1), fill=255)
                img.paste(tile, (x0, y0), mask)
    elif ann["type"] == "erase" and base_img is not None:
        # 自由擦除：沿路径把笔刷圆形区域恢复为原始截图像素
        radius = max(4, int(ann.get("brush", 28))) / 2
        for px, py in pts:
            x0, y0 = max(0, int(px - radius)), max(0, int(py - radius))
            x1, y1 = min(img.width, int(px + radius)), min(img.height, int(py + radius))
            w, h = x1 - x0, y1 - y0
            if w <= 2 or h <= 2:
                continue
            mask = Image.new("L", (w, h), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, w - 1, h - 1), fill=255)
            img.paste(base_img.crop((x0, y0, x1, y1)), (x0, y0), mask)


def bbox_of(ann: dict) -> tuple:
    """标注的包围框（用于选中框显示与点击命中）"""
    pts = ann.get("points") or []
    if not pts:
        return (0, 0, 0, 0)
    typ = ann["type"]
    if typ == "text":
        font = font_path(int(ann.get("font_size", 20)))
        d = ImageDraw.Draw(Image.new("RGB", (1, 1)))
        box = d.textbbox((0, 0), ann.get("text", ""), font=font)
        return (pts[0][0] - 5, pts[0][1] - 5, pts[0][0] + box[2] + 6, pts[0][1] + ann.get("font_size", 20) + 8)
    if typ == "number":
        r = max(13, int(ann.get("font_size", 20)) * 0.78) + 4
        return (pts[0][0] - r, pts[0][1] - r, pts[0][0] + r, pts[0][1] + r)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    pad = max(5, ann.get("width", 3) * 1.5)
    if typ == "arrow":
        pad = max(pad, max(18, ann.get("width", 3) * 4.8))
    if typ == "highlighter":
        pad = max(pad, ann.get("width", 3) * 2)
    if typ in ("mosaic", "erase") and not ann.get("rect_mode"):
        pad = max(pad, ann.get("brush", 28) / 2 + 4)
    return (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)


def _dashed_box(draw, box, color=(37, 99, 235, 235), dash=7, width=2):
    x0, y0, x1, y1 = box
    for x in range(int(x0), int(x1), dash * 2):
        draw.line([(x, y0), (min(x + dash, x1), y0)], fill=color, width=width)
        draw.line([(x, y1), (min(x + dash, x1), y1)], fill=color, width=width)
    for y in range(int(y0), int(y1), dash * 2):
        draw.line([(x0, y), (x0, min(y + dash, y1))], fill=color, width=width)
        draw.line([(x1, y), (x1, min(y + dash, y1))], fill=color, width=width)
    for cx, cy in ((x0, y0), (x1, y0), (x0, y1)):
        draw.ellipse((cx - 4, cy - 4, cx + 4, cy + 4), fill=(255, 255, 255, 255),
                     outline=color, width=2)
    # 右下角缩放把手：拖动即可放大 / 缩小选中对象
    draw.rectangle((x1 - 7, y1 - 7, x1 + 7, y1 + 7), fill=(37, 99, 235, 255),
                   outline=(255, 255, 255, 255), width=2)
    draw.line([(x1 - 3, y1 + 3), (x1 + 3, y1 - 3)], fill=(255, 255, 255, 255), width=2)
    draw.line([(x1 - 3, y1 + 3), (x1 + 3, y1 + 3), (x1 + 3, y1 - 3)],
              fill=(255, 255, 255, 255), width=1)


def render_image(base: Image.Image, annotations: list, watermark: str = "", crop_rect=None, selected=None) -> Image.Image:
    base_rgba = base.convert("RGBA")
    img = base_rgba.copy()
    for ann in annotations:
        draw_annotation(img, ann, base_rgba)
    if watermark:
        draw = ImageDraw.Draw(img, "RGBA")
        font = font_path(18)
        bbox = draw.textbbox((0, 0), watermark, font=font)
        tw = bbox[2] - bbox[0]
        draw.text((img.width - tw - 20, img.height - 30), watermark, font=font,
                  fill=(255, 255, 255, 150), stroke_width=1, stroke_fill=(15, 23, 42, 120))
    if crop_rect:
        x0, y0, x1, y1 = crop_rect
        draw = ImageDraw.Draw(img, "RGBA")
        draw.rectangle((0, 0, img.width, y0), fill=(15, 23, 42, 110))
        draw.rectangle((0, y1, img.width, img.height), fill=(15, 23, 42, 110))
        draw.rectangle((0, y0, x0, y1), fill=(15, 23, 42, 110))
        draw.rectangle((x1, y0, img.width, y1), fill=(15, 23, 42, 110))
        draw.rectangle((x0, y0, x1, y1), outline=(59, 130, 246, 255), width=2)
    if selected is not None and any(a is selected for a in annotations):
        box = bbox_of(selected)
        if box[2] > box[0] and box[3] > box[1]:
            _dashed_box(ImageDraw.Draw(img, "RGBA"), box)
    return img.convert("RGB")


def dist_to_segment(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx == 0 and dy == 0:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def hit_test(ann, p):
    pts = ann.get("points") or []
    if not pts:
        return False
    t = ann["type"]
    if t in ("pen", "highlighter", "line", "arrow"):
        tol = max(12, ann.get("width", 3) * 3.0) if t == "arrow" else max(9, ann.get("width", 3) * 2.2)
        return any(dist_to_segment(p, pts[i - 1], pts[i]) <= tol for i in range(1, len(pts)))
    if t in ("mosaic", "erase") and not ann.get("rect_mode"):
        tol = max(6, ann.get("brush", 28) / 2 + 4)
        if len(pts) == 1:
            return math.hypot(p[0] - pts[0][0], p[1] - pts[0][1]) <= tol
        return any(dist_to_segment(p, pts[i - 1], pts[i]) <= tol for i in range(1, len(pts)))
    if t in ("rect", "ellipse", "mosaic"):
        if len(pts) < 2:
            return False
        x0, y0 = min(pts[0][0], pts[1][0]), min(pts[0][1], pts[1][1])
        x1, y1 = max(pts[0][0], pts[1][0]), max(pts[0][1], pts[1][1])
        if t == "ellipse":
            nx = (p[0] - (x0 + x1) / 2) / max(1, (x1 - x0) / 2 + 6)
            ny = (p[1] - (y0 + y1) / 2) / max(1, (y1 - y0) / 2 + 6)
            return nx * nx + ny * ny <= 1
        return x0 - 5 <= p[0] <= x1 + 5 and y0 - 5 <= p[1] <= y1 + 5
    if t == "number":
        return math.hypot(p[0] - pts[0][0], p[1] - pts[0][1]) <= max(15, ann.get("font_size", 20) * 0.8)
    if t == "text":
        font = font_path(int(ann.get("font_size", 20)))
        d = ImageDraw.Draw(Image.new("RGB", (1, 1)))
        box = d.textbbox((0, 0), ann.get("text", ""), font=font)
        return pts[0][0] - 4 <= p[0] <= pts[0][0] + box[2] + 4 and \
            pts[0][1] - 4 <= p[1] <= pts[0][1] + ann.get("font_size", 20) + 4
    return False


def copy_image_to_clipboard(img: Image.Image) -> bool:
    try:
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="BMP")
        data = buf.getvalue()[14:]  # 去掉 BITMAPFILEHEADER
        win32clipboard.OpenClipboard()
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32con.CF_DIB, data)
        win32clipboard.CloseClipboard()
        return True
    except Exception:
        try:
            win32clipboard.CloseClipboard()
        except Exception:
            pass
        return False


def stamp_name(ext="png", title=""):
    """按源窗口标题 + 时间戳智能命名；标题不可用时退回默认前缀"""
    import re
    from datetime import datetime
    prefix = "SnipStudio-"
    clean = re.sub(r'[\\/:*?"<>|\r\n\t]', "", title or "").strip()
    if clean and "SnipStudio" not in clean:
        prefix = clean[:24] + "-"
    return prefix + datetime.now().strftime("%Y%m%d-%H%M%S") + "." + ext


class EditorWindow:
    def __init__(self, master, image: Image.Image, on_pin=None, on_history=None,
                 title="SnipStudio 截图编辑", source_title=""):
        self.master = master
        self.on_pin = on_pin
        self.on_history = on_history
        self.source_title = source_title if load_settings().get("smart_name", True) else ""
        self.base = image.convert("RGB")
        self.annotations = []
        self.undo_stack = []
        self.redo_stack = []
        self.drawing = None
        self.crop_rect = None
        self.next_number = 1
        self.photo = None
        self.selected = None       # 当前选中的标注对象
        self.moving = None         # (起点, 原始 points)
        self._move_before = None   # 移动前的快照，用于撤销
        self.resizing = None       # 缩放拖拽状态
        self._resize_before = None # 拖拽/滚轮缩放前的快照
        self._last_scale_edit = 0  # 滚轮与快捷键防抖时间戳
        self.zoom_mode = "fit"     # fit 适应窗口 / value 固定比例
        self.zoom_value = 1.0
        self.img_off = (0, 0)      # 图片在画布中的居中偏移
        self._cfg_job = None

        self.tool = "select"
        self.color = "#ef4444"
        self.width = 3
        self.opacity = 1.0
        self.font_size = 20
        self.block_size = 10
        self.brush_size = 28
        self.fill = False
        self.watermark = ""
        settings = load_settings()
        self.default_format = settings.get("format", "png")
        self.auto_save_history = settings.get("auto_save_history", True)

        self.win = tk.Toplevel(master)
        self.win.title(title)
        self.win.attributes("-topmost", True)
        self.win.configure(bg="#f1f5f9")

        sw = master.winfo_screenwidth()
        sh = master.winfo_screenheight()
        panel_w = 72 + 186 + 24
        chrome_h = 140
        self.scale = min(1.0, (sw - panel_w - 40) / self.base.width, (sh - chrome_h - 40) / self.base.height)
        self.scale = max(0.1, self.scale)
        disp_w = max(1, round(self.base.width * self.scale))
        disp_h = max(1, round(self.base.height * self.scale))
        win_w = min(sw - 40, max(820, disp_w + panel_w))
        win_h = min(sh - 40, max(560, disp_h + chrome_h))
        self.win.geometry(f"{win_w}x{win_h}+{(sw - win_w)//2}+{(sh - win_h)//2}")
        self.win.minsize(760, 500)

        self._build_ui()
        self.win.update()  # 让窗口真正映射，才能拿到画布真实尺寸算适应比例
        self._bind_events()
        self._sync_state()
        self._update_prop_availability()
        self.render()
        self.status("已载入截图 · 滚轮缩放画面 / 中键拖动平移 · 顶栏「美化」可一键出高级成片")

    def _build_ui(self):
        top = tk.Frame(self.win, bg="#111827", height=52)
        top.pack(fill="x", side="top")
        top.pack_propagate(False)
        tk.Label(top, text="◆  SnipStudio", bg="#111827", fg="#ffffff",
                 font=("Microsoft YaHei UI", 11, "bold")).pack(side="left", padx=14)
        self.meta_var = tk.StringVar()
        tk.Label(top, textvariable=self.meta_var, bg="#111827", fg="#94a3b8",
                 font=("Microsoft YaHei UI", 9)).pack(side="left")

        def tbtn(text, cmd, primary=False, width=7):
            b = tk.Button(top, text=text, command=cmd, relief="flat", width=width,
                          bg="#2563eb" if primary else "#1f2937",
                          fg="#ffffff" if primary else "#cbd5e1",
                          activebackground="#1d4ed8" if primary else "#334155",
                          activeforeground="#ffffff",
                          font=("Microsoft YaHei UI", 9), cursor="hand2", bd=0, pady=5)
            b.pack(side="right", padx=3, pady=9)
            return b

        tbtn("关闭", self.close)
        tbtn("美化", self.beautify_image)
        tbtn("贴图", self.pin_image, primary=True)
        tbtn("保存", self.save_image)
        tbtn("复制", self.copy_image)
        tbtn("存历史", self.save_history)
        tbtn("清空", self.clear_annotations)
        self.btn_redo = tbtn("重做", self.redo)
        self.btn_undo = tbtn("撤销", self.undo)

        body = tk.Frame(self.win, bg="#f1f5f9")
        body.pack(fill="both", expand=True)

        # 左工具栏
        left = tk.Frame(body, bg="#ffffff", width=72)
        left.pack(fill="y", side="left", padx=(0, 1))
        left.pack_propagate(False)
        self.tool_buttons = {}
        for key, icon, label in TOOLS:
            b = tk.Button(left, text=f"{icon}\n{label}", width=8, relief="flat", bd=0, pady=4,
                          bg="#ffffff", fg="#475569", activebackground="#eff6ff",
                          font=("Microsoft YaHei UI", 9), cursor="hand2",
                          command=lambda k=key: self.set_tool(k))
            b.pack(fill="x", padx=3, pady=1)
            self.tool_buttons[key] = b

        # 右属性栏
        right = tk.Frame(body, bg="#ffffff", width=186)
        right.pack(fill="y", side="right", padx=(1, 0))
        right.pack_propagate(False)
        self._build_props(right)

        # 画布区（带滚动条，放大后可拖动查看）
        center = tk.Frame(body, bg="#e9eef5")
        center.pack(fill="both", expand=True)
        center.grid_rowconfigure(0, weight=1)
        center.grid_columnconfigure(0, weight=1)
        self.hbar = tk.Scrollbar(center, orient="horizontal")
        self.vbar = tk.Scrollbar(center, orient="vertical")
        self.canvas = tk.Canvas(center, bg="#e9eef5", highlightthickness=0, cursor="crosshair",
                                xscrollcommand=self.hbar.set, yscrollcommand=self.vbar.set)
        self.hbar.config(command=self.canvas.xview)
        self.vbar.config(command=self.canvas.yview)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.vbar.grid(row=0, column=1, sticky="ns")
        self.hbar.grid(row=1, column=0, sticky="ew")
        self.vbar.grid_remove()
        self.hbar.grid_remove()

        # 底部状态栏 + 缩放控件
        footer = tk.Frame(self.win, bg="#ffffff")
        footer.pack(fill="x", side="bottom")
        self.status_var = tk.StringVar()
        tk.Label(footer, textvariable=self.status_var, bg="#ffffff", fg="#64748b",
                 anchor="w", font=("Microsoft YaHei UI", 8)).pack(side="left", fill="x", expand=True)
        self.coord_var = tk.StringVar()
        tk.Label(footer, textvariable=self.coord_var, bg="#ffffff", fg="#94a3b8",
                 font=("Microsoft YaHei UI", 8)).pack(side="right", padx=10)
        self.zoom_var = tk.StringVar(value="100%")
        zoom_bar = tk.Frame(footer, bg="#ffffff")
        zoom_bar.pack(side="right", padx=6, pady=3)
        def zbtn(text, cmd, width=5):
            tk.Button(zoom_bar, text=text, command=cmd, width=width, relief="flat", bd=0,
                      bg="#f1f5f9", font=("Microsoft YaHei UI", 8),
                      cursor="hand2").pack(side="left", padx=2)
        zbtn("−", lambda: self.zoom_by(1 / 1.25), 3)
        tk.Label(zoom_bar, textvariable=self.zoom_var, bg="#ffffff", fg="#2563eb",
                 width=6, font=("Microsoft YaHei UI", 9, "bold")).pack(side="left")
        zbtn("＋", lambda: self.zoom_by(1.25), 3)
        zbtn("适应", lambda: self.set_zoom("fit"), 5)
        zbtn("100%", lambda: self.set_zoom(1.0), 5)

    def _build_props(self, parent):
        tk.Label(parent, text="颜色", bg="#ffffff", fg="#334155",
                 font=("Microsoft YaHei UI", 9, "bold"), anchor="w").pack(fill="x", padx=10, pady=(12, 4))
        sw = tk.Frame(parent, bg="#ffffff")
        sw.pack(fill="x", padx=10)
        self.swatch_buttons = []
        for i, col in enumerate(COLORS):
            b = tk.Button(sw, bg=col, width=3, height=1, relief="solid", bd=1,
                          cursor="hand2", command=lambda c=col: self.set_color(c))
            b.grid(row=i // 4, column=i % 4, padx=3, pady=3)
            self.swatch_buttons.append((b, col))
        tk.Button(parent, text="自定义颜色…", command=self.pick_color, relief="flat", bg="#f1f5f9",
                  font=("Microsoft YaHei UI", 8), cursor="hand2").pack(fill="x", padx=10, pady=(4, 10))

        self.prop_rows = {}
        self.width_var = tk.IntVar(value=3)
        self.prop_rows["width"] = self._slider(parent, "线条粗细", self.width_var, 1, 24, "px")
        self.opacity_var = tk.IntVar(value=100)
        self.prop_rows["opacity"] = self._slider(parent, "透明度", self.opacity_var, 20, 100, "%")
        self.font_var = tk.IntVar(value=20)
        self.prop_rows["font"] = self._slider(parent, "字号", self.font_var, 8, 120, "px")
        self.block_var = tk.IntVar(value=10)
        self.prop_rows["block"] = self._slider(parent, "马赛克粒度", self.block_var, 4, 28, "px")
        self.brush_var = tk.IntVar(value=28)
        self.prop_rows["brush"] = self._slider(parent, "涂抹笔刷（打码/橡皮）", self.brush_var, 8, 80, "px")

        self.fill_var = tk.BooleanVar(value=False)
        self.fill_check = tk.Checkbutton(parent, text="形状半透明填充", variable=self.fill_var,
                                        bg="#ffffff", command=self._on_prop_change,
                                        font=("Microsoft YaHei UI", 9), anchor="w")
        self.fill_check.pack(fill="x", padx=8)
        tk.Label(parent, text="水印文字（可选）", bg="#ffffff", fg="#334155",
                 font=("Microsoft YaHei UI", 9, "bold"), anchor="w").pack(fill="x", padx=10, pady=(8, 3))
        self.wm_var = tk.StringVar()
        tk.Entry(parent, textvariable=self.wm_var, relief="solid", bd=1,
                 font=("Microsoft YaHei UI", 9)).pack(fill="x", padx=10)
        self.wm_var.trace_add("write", lambda *_: setattr(self, "watermark", self.wm_var.get().strip()) or self.render())

        self.crop_frame = tk.Frame(parent, bg="#ffffff")
        tk.Button(self.crop_frame, text="应用裁剪", command=self.apply_crop, bg="#2563eb", fg="#fff",
                  relief="flat", font=("Microsoft YaHei UI", 9, "bold"), cursor="hand2").pack(fill="x", pady=4)
        tk.Button(self.crop_frame, text="取消裁剪", command=self.cancel_crop, bg="#f1f5f9",
                  relief="flat", font=("Microsoft YaHei UI", 9), cursor="hand2").pack(fill="x")

        tk.Label(parent, text="M 自由打码 · E 自由擦除\nShift+拖拽 矩形打码 · Delete 删对象\nV 选择 · 滚轮缩放画面 · 中键平移", bg="#ffffff",
                 fg="#94a3b8", justify="left", font=("Microsoft YaHei UI", 8)).pack(anchor="w", padx=10, pady=14)

    def _slider(self, parent, label, var, lo, hi, unit):
        row = tk.Frame(parent, bg="#ffffff")
        row.pack(fill="x", padx=10, pady=(6, 2))
        lab = tk.Label(row, text=label, bg="#ffffff", fg="#334155", font=("Microsoft YaHei UI", 9))
        lab.pack(side="left")
        val = tk.Label(row, textvariable=var, bg="#ffffff", fg="#2563eb", font=("Microsoft YaHei UI", 9, "bold"))
        val.pack(side="right")
        scale = tk.Scale(parent, from_=lo, to=hi, variable=var, orient="horizontal", showvalue=False,
                         bg="#ffffff", troughcolor="#e2e8f0", activebackground="#2563eb",
                         highlightthickness=0, bd=0, length=160, sliderlength=12,
                         command=lambda *_: self._on_prop_change())
        scale.pack(fill="x", padx=6)
        return (row, scale)

    def _update_prop_availability(self):
        """按当前工具只亮出相关属性，界面更干净"""
        groups = {
            "select": {"width", "opacity", "font", "block", "brush", "fill"},
            "pen": {"width", "opacity"}, "highlighter": {"width", "opacity"},
            "line": {"width", "opacity"}, "arrow": {"width", "opacity"},
            "rect": {"width", "opacity", "fill"}, "ellipse": {"width", "opacity", "fill"},
            "text": {"font", "opacity"}, "number": {"font"},
            "mosaic": {"block", "brush"}, "eraser": {"brush"}, "crop": set(),
        }
        active = groups.get(self.tool, set())
        for name, (row, scale) in self.prop_rows.items():
            on = name in active
            scale.config(state="normal" if on else "disabled",
                         troughcolor="#e2e8f0" if on else "#f8fafc")
            for child in row.winfo_children():
                try:
                    child.config(fg="#2563eb" if on and isinstance(child, tk.Label) and child == row.winfo_children()[-1]
                                 else ("#334155" if on else "#cbd5e1"))
                except Exception:
                    pass
        self.fill_check.config(state="normal" if "fill" in active else "disabled")

    def _sync_state(self):
        target = self.selected
        self.width_var.set(int(target["width"]) if target else self.width)
        self.opacity_var.set(int((target["opacity"] if target else self.opacity) * 100))
        self.font_var.set(int(target["font_size"]) if target else self.font_size)
        self.block_var.set(int(target["block_size"]) if target else self.block_size)
        self.brush_var.set(int(target.get("brush", self.brush_size)) if target else self.brush_size)
        self.fill_var.set(bool(target["fill"]) if target else self.fill)
        shown_color = target["color"] if target else self.color
        for b, col in self.swatch_buttons:
            b.config(relief="solid" if col == shown_color else "flat", bd=2 if col == shown_color else 1)
        for key, b in self.tool_buttons.items():
            active = key == self.tool
            b.config(bg="#eff6ff" if active else "#ffffff", fg="#2563eb" if active else "#475569",
                     font=("Microsoft YaHei UI", 9, "bold" if active else "normal"))
        self.btn_undo.config(state="normal" if self.undo_stack else "disabled")
        self.btn_redo.config(state="normal" if self.redo_stack else "disabled")
        self.crop_frame.pack_forget()
        if self.tool == "crop":
            self.crop_frame.pack(fill="x", padx=10, pady=4)

    def set_tool(self, key):
        self.tool = key
        self.drawing = None
        self.selected = None
        self.moving = None
        self.resizing = None
        if key != "crop":
            self.crop_rect = None
        self.canvas.config(cursor="fleur" if key == "select" else "crosshair")
        self._sync_state()
        if hasattr(self, "prop_rows"):
            self._update_prop_availability()
        self.render()
        tips = {
            "select": "选择：点击标注拖动移动 · 拖右下角把手或滚轮缩放 · 双击改文字",
            "text": "文字：点击画面输入文字，放下后可随时移动与修改",
            "number": "序号：点击放置步骤编号，自动递增",
            "mosaic": "马赛克：像画笔一样随手涂抹打码；按住 Shift 拖拽为整块矩形打码",
            "crop": "裁剪：拖出保留区域后点「应用裁剪」",
            "eraser": "橡皮：像画笔一样拖着自由擦除标注；选中对象按 Delete 可整个删除",
        }
        self.status(tips.get(key, "按住鼠标拖动即可绘制，按 V 切回选择工具"))

    def set_color(self, col):
        self.color = col
        if self.selected is not None:
            self.selected["color"] = col
            self.render()
        self._sync_state()

    def pick_color(self):
        col, _ = colorchooser.askcolor(color=self.color, parent=self.win)
        if col:
            self.set_color("#%02x%02x%02x" % tuple(int(v) for v in col))

    def _on_prop_change(self, *_):
        """选中对象后，调属性即改这个对象；未选中时只影响后续新标注"""
        if self.selected is not None:
            a = self.selected
            a["width"] = self.width_var.get()
            a["opacity"] = self.opacity_var.get() / 100.0
            a["font_size"] = self.font_var.get()
            a["block_size"] = self.block_var.get()
            a["brush"] = self.brush_var.get()
            a["fill"] = bool(self.fill_var.get())
        else:
            self.width = self.width_var.get()
            self.opacity = self.opacity_var.get() / 100.0
            self.font_size = self.font_var.get()
            self.block_size = self.block_var.get()
            self.brush_size = self.brush_var.get()
            self.fill = bool(self.fill_var.get())
        self.render()

    def _find_hit(self, p):
        """逆序命中：选择工具用包围框（更好点中），橡皮工具用精确命中"""
        for a in reversed(self.annotations):
            if self.tool == "select":
                x0, y0, x1, y1 = bbox_of(a)
                if x0 <= p[0] <= x1 and y0 <= p[1] <= y1:
                    return a
            elif hit_test(a, p):
                return a
        return None

    def select(self, ann):
        self.selected = ann
        self._sync_state()
        self.render()
        if ann:
            tip = "双击编辑内容 · " if ann["type"] in ("text", "number") else ""
            self.status(f"已选中「{ann['type']}」· 拖动移动 / 右下角把手或滚轮缩放 / {tip}Delete 删除")

    def _handle_hit(self, p):
        """是否点在选中对象的右下角缩放把手上"""
        if self.selected is None:
            return False
        x0, y0, x1, y1 = bbox_of(self.selected)
        tol = 11 / max(0.15, self.scale)
        return abs(p[0] - x1) <= tol and abs(p[1] - y1) <= tol

    def _apply_resize(self, ratio):
        """按比例缩放选中对象：文字/序号改字号，其余改顶点"""
        a = self.selected
        if a is None or self.resizing is None:
            return
        ratio = max(0.2, min(6.0, ratio))
        self.resizing["ratio"] = ratio
        if a["type"] in ("text", "number"):
            a["font_size"] = max(8, min(120, round(self.resizing["font"] * ratio)))
            self.font_var.set(a["font_size"])
        else:
            ox, oy = self.resizing["box"][0], self.resizing["box"][1]
            a["points"] = [(ox + (x - ox) * ratio, oy + (y - oy) * ratio)
                           for x, y in self.resizing["points"]]
            a["width"] = max(1, min(48, round(self.resizing["width"] * ratio)))
            if a["type"] in ("mosaic", "erase") and not a.get("rect_mode"):
                a["brush"] = max(8, min(160, round(self.resizing["brush"] * ratio)))
                self.brush_var.set(a["brush"])
        self.render()

    def scale_selected(self, factor):
        """滚轮 / 快捷键缩放，带撤销防抖（0.6 秒内的连续调整算 1 步）"""
        a = self.selected
        if a is None:
            return
        import time
        now = time.time()
        if now - self._last_scale_edit > 0.6:
            self.push_undo()
        self._last_scale_edit = now
        if a["type"] in ("text", "number"):
            size = max(8, min(120, int(a["font_size"] * factor)))
            if size == a["font_size"]:
                size = max(8, min(120, a["font_size"] + (1 if factor > 1 else -1)))
            a["font_size"] = size
            self.font_var.set(size)
            self.status(f"文字字号 {size} px · Ctrl+Z 可撤销")
        else:
            x0, y0, x1, y1 = bbox_of(a)
            ox, oy = (x0 + x1) / 2, (y0 + y1) / 2
            a["points"] = [(ox + (x - ox) * factor, oy + (y - oy) * factor) for x, y in a["points"]]
            a["width"] = max(1, min(48, round(a["width"] * factor)))
            if a["type"] in ("mosaic", "erase") and not a.get("rect_mode"):
                a["brush"] = max(8, min(160, round(a.get("brush", 28) * factor)))
                self.brush_var.set(a["brush"])
            self.status("标注已缩放 · Ctrl+Z 可撤销")
        self.render()

    def edit_selected(self):
        a = self.selected
        if a is None or a["type"] not in ("text", "number"):
            return
        if a["type"] == "text":
            txt = simpledialog.askstring("编辑文字", "修改标注文字：",
                                         initialvalue=a.get("text", ""), parent=self.win)
            if txt is not None and txt.strip():
                self.push_undo()
                a["text"] = txt.strip()
                self.render()
                self.status("文字已更新 · 拖右下角把手 / 滚轮 / +- 可放大缩小，右侧字号也可调")
        else:
            val = simpledialog.askinteger("编辑序号", "输入步骤编号：",
                                          initialvalue=a.get("value", 1), parent=self.win)
            if val is not None:
                self.push_undo()
                a["value"] = val
                self.render()
                self.status("序号已更新")

    def delete_selected(self):
        a = self.selected
        if a is None:
            return
        self.push_undo()
        self.annotations = [x for x in self.annotations if x is not a]
        self.selected = None
        self._sync_state()
        self.render()
        self.status("已删除选中标注，Ctrl+Z 可撤销")

    def status(self, text):
        self.status_var.set(text)

    def _canvas_pos(self, e):
        return ((self.canvas.canvasx(e.x) - self.img_off[0]) / self.scale,
                (self.canvas.canvasy(e.y) - self.img_off[1]) / self.scale)

    def _make_ann(self, kind, p):
        kind = {"eraser": "erase"}.get(kind, kind)
        return {
            "type": kind, "color": self.color, "width": self.width_var.get(),
            "opacity": self.opacity_var.get() / 100.0, "font_size": self.font_var.get(),
            "block_size": self.block_var.get(), "brush": self.brush_var.get(),
            "fill": self.fill_var.get(), "points": [p],
        }

    def snapshot(self):
        import copy
        return (self.base.copy(), copy.deepcopy(self.annotations), self.next_number)

    def push_undo(self):
        self.undo_stack.append(self.snapshot())
        if len(self.undo_stack) > 20:
            self.undo_stack.pop(0)
        self.redo_stack.clear()
        self._sync_state()

    def restore(self, snap):
        import copy
        self.base, self.annotations, self.next_number = snap[0], copy.deepcopy(snap[1]), snap[2]
        self.selected = None
        self.moving = None
        self.resizing = None
        self.render()
        self._sync_state()

    def undo(self):
        if not self.undo_stack:
            return
        self.redo_stack.append(self.snapshot())
        self.restore(self.undo_stack.pop())
        self.status("已撤销")

    def redo(self):
        if not self.redo_stack:
            return
        self.undo_stack.append(self.snapshot())
        self.restore(self.redo_stack.pop())
        self.status("已重做")

    def clear_annotations(self):
        if not self.annotations:
            return
        self.push_undo()
        self.annotations.clear()
        self.selected = None
        self.next_number = 1
        self.render()
        self.status("已清空标注，可 Ctrl+Z 撤销")

    def _fit_scale(self):
        view_w = max(120, self.canvas.winfo_width())
        view_h = max(120, self.canvas.winfo_height())
        return max(0.1, min(1.0, (view_w - 24) / self.base.width,
                            (view_h - 24) / self.base.height))

    def _current_zoom(self):
        if self.zoom_mode == "fit":
            return self._fit_scale()
        return max(0.1, min(4.0, self.zoom_value))

    def set_zoom(self, value):
        if value == "fit":
            self.zoom_mode = "fit"
        else:
            self.zoom_mode = "value"
            self.zoom_value = max(0.1, min(4.0, float(value)))
        self.render()
        self.status(f"画面缩放 {int(self.scale * 100)}% · 中键拖动可平移")

    def zoom_by(self, factor):
        self.zoom_mode = "value"
        self.zoom_value = max(0.1, min(4.0, self.scale * factor))
        self.render()
        self.status(f"画面缩放 {int(self.scale * 100)}% · 中键拖动可平移")

    def _on_win_configure(self, _=None):
        if self.zoom_mode != "fit":
            return
        size = (self.win.winfo_width(), self.win.winfo_height())
        if size == getattr(self, "_last_win_size", None):
            return
        self._last_win_size = size
        if self._cfg_job:
            try:
                self.win.after_cancel(self._cfg_job)
            except Exception:
                pass
        self._cfg_job = self.win.after(120, self.render)

    def _update_scrollbars(self, dw, dh, view_w, view_h):
        if dw > view_w:
            self.hbar.grid()
        else:
            self.hbar.grid_remove()
        if dh > view_h:
            self.vbar.grid()
        else:
            self.vbar.grid_remove()

    def render(self):
        anns = list(self.annotations)
        if self.drawing:
            anns.append(self.drawing)
        img = render_image(self.base, anns, self.watermark, self.crop_rect,
                           None if self.drawing else self.selected)
        self.scale = self._current_zoom()
        if abs(self.scale - 1.0) < 0.005:
            shown = img
        else:
            shown = img.resize(
                (max(1, round(img.width * self.scale)), max(1, round(img.height * self.scale))),
                Image.Resampling.LANCZOS)
        self.photo = to_photo(shown, self.master)
        dw, dh = shown.size
        view_w = max(1, self.canvas.winfo_width())
        view_h = max(1, self.canvas.winfo_height())
        offx, offy = max(0, (view_w - dw) // 2), max(0, (view_h - dh) // 2)
        self.img_off = (offx, offy)
        self.canvas.delete("all")
        self.canvas.create_image(offx, offy, anchor="nw", image=self.photo)
        self.canvas.config(scrollregion=(0, 0, max(view_w, offx + dw), max(view_h, offy + dh)))
        self._update_scrollbars(offx + dw, offy + dh, view_w, view_h)
        self.zoom_var.set(str(int(self.scale * 100)) + "%")
        self.meta_var.set(f"  {img.width} × {img.height} px  ·  {len(self.annotations)} 个标注  ·  {int(self.scale*100)}%")

    def _on_down(self, e):
        p = self._canvas_pos(e)
        if self.tool == "select":
            if self._handle_hit(p):
                a = self.selected
                self.resizing = {
                    "start": p, "box": bbox_of(a), "font": a.get("font_size", 20),
                    "points": [tuple(pt) for pt in a["points"]],
                    "width": a.get("width", 3), "brush": a.get("brush", 28), "ratio": 1.0,
                }
                self._resize_before = self.snapshot()
                self.status("拖动缩放中 · 松手完成，Ctrl+Z 可撤销")
                return
            ann = self._find_hit(p)
            self.select(ann)
            if ann:
                self.moving = (p, [tuple(pt) for pt in ann["points"]])
                self._move_before = self.snapshot()
            return
        if self.tool == "text":
            txt = simpledialog.askstring("文字标注", "输入标注文字：", parent=self.win)
            if txt and txt.strip():
                self.push_undo()
                ann = self._make_ann("text", p)
                ann["text"] = txt.strip()
                self.annotations.append(ann)
                self.set_tool("select")
                self.select(ann)
                self.status("文字已添加 · 拖动可移动 / 双击可改内容 / 右侧可改样式")
            return
        if self.tool == "number":
            self.push_undo()
            ann = self._make_ann("number", p)
            ann["value"] = self.next_number
            self.next_number += 1
            self.annotations.append(ann)
            self.set_tool("select")
            self.select(ann)
            self.status("序号已添加 · 拖动可移动 / 双击可改编号")
            return
        if self.tool == "crop":
            self.crop_rect = (p[0], p[1], p[0], p[1])
            self.render()
            return
        self.drawing = self._make_ann(self.tool, p)
        if self.tool == "mosaic":
            # 按住 Shift 拖拽 = 整块矩形打码；默认 = 像画笔一样自由涂抹
            self.drawing["rect_mode"] = bool(getattr(e, "state", 0) & 0x0001)
        self.render()

    def _on_move(self, e):
        p = self._canvas_pos(e)
        if self.resizing and self.selected is not None:
            r = self.resizing
            ox, oy = r["box"][0], r["box"][1]
            d0 = max(1.0, math.hypot(r["box"][2] - ox, r["box"][3] - oy))
            d1 = math.hypot(p[0] - ox, p[1] - oy)
            self._apply_resize(d1 / d0)
            return
        if self.moving and self.selected is not None:
            start, original = self.moving
            dx, dy = p[0] - start[0], p[1] - start[1]
            self.selected["points"] = [(x + dx, y + dy) for x, y in original]
            self.render()
            return
        if self.tool == "crop" and self.crop_rect:
            x0, y0, _, _ = self.crop_rect
            self.crop_rect = (min(x0, p[0]), min(y0, p[1]), max(x0, p[0]), max(y0, p[1]))
            self.render()
            return
        if not self.drawing:
            return
        ann = self.drawing
        if ann["type"] in ("mosaic", "erase") and not ann.get("rect_mode"):
            # 自由打码 / 自由擦除：按笔刷半径的 1/3 采样路径点，形成连续涂抹
            last = ann["points"][-1]
            step = max(2, ann.get("brush", 28) / 3)
            if math.hypot(p[0] - last[0], p[1] - last[1]) >= step:
                ann["points"].append(p)
        elif ann["type"] in ("pen", "highlighter"):
            last = ann["points"][-1]
            if math.hypot(p[0] - last[0], p[1] - last[1]) >= 1.2 / max(0.4, self.scale):
                ann["points"].append(p)
            else:
                ann["points"][-1] = p
        else:
            ann["points"] = [ann["points"][0], p]
        self.render()

    def _on_up(self, e):
        if self.resizing:
            ratio = self.resizing.get("ratio", 1.0)
            if abs(ratio - 1.0) > 0.01 and self._resize_before is not None:
                self.undo_stack.append(self._resize_before)
                if len(self.undo_stack) > 20:
                    self.undo_stack.pop(0)
                self.redo_stack.clear()
                a = self.selected
                extra = f"，字号 {a['font_size']} px" if a and a["type"] in ("text", "number") else ""
                self.status(f"已缩放标注{extra} · Ctrl+Z 可撤销")
            self.resizing = None
            self._resize_before = None
            self._sync_state()
            return
        if self.moving:
            start, original = self.moving
            p = self._canvas_pos(e)
            moved = abs(p[0] - start[0]) > 0.6 or abs(p[1] - start[1]) > 0.6
            if moved and self._move_before is not None:
                self.undo_stack.append(self._move_before)
                if len(self.undo_stack) > 20:
                    self.undo_stack.pop(0)
                self.redo_stack.clear()
                self.status("已移动标注，Ctrl+Z 可撤销")
            self.moving = None
            self._move_before = None
            self._sync_state()
            return
        if self.tool == "crop":
            if self.crop_rect and (self.crop_rect[2] - self.crop_rect[0] < 10 or
                                   self.crop_rect[3] - self.crop_rect[1] < 10):
                self.crop_rect = None
                self.render()
            return
        if not self.drawing:
            return
        self.push_undo()
        self.annotations.append(self.drawing)
        self.drawing = None
        self.render()

    def apply_crop(self):
        r = self.crop_rect
        if not r or r[2] - r[0] < 10 or r[3] - r[1] < 10:
            self.status("请先拖出不小于 10×10 的裁剪区域")
            return
        self.push_undo()
        x0, y0, x1, y1 = [max(0, int(round(v))) for v in r]
        x1, y1 = min(self.base.width, x1), min(self.base.height, y1)
        self.base = self.base.crop((x0, y0, x1, y1))
        self.annotations.clear()
        self.next_number = 1
        self.crop_rect = None
        self.set_tool("select")
        self.render()
        self.status(f"已裁剪为 {x1 - x0} × {y1 - y0} px（Ctrl+Z 可撤销）")

    def cancel_crop(self):
        self.crop_rect = None
        self.render()
        self.status("已取消裁剪")

    def final_image(self):
        return render_image(self.base, self.annotations, self.watermark)

    def copy_image(self):
        ok = copy_image_to_clipboard(self.final_image())
        self.status("已复制到剪贴板，可直接粘贴到文档或聊天" if ok else "复制失败，请点「保存」")

    def save_image(self):
        ext = "jpg" if self.default_format == "jpeg" else "png"
        path = filedialog.asksaveasfilename(
            parent=self.win, defaultextension="." + ext, initialdir=str(SHOT_DIR),
            initialfile=stamp_name(ext, self.source_title),
            filetypes=[("PNG 图片", "*.png"), ("JPEG 图片", "*.jpg;*.jpeg")]
        )
        if not path:
            return
        img = self.final_image()
        if path.lower().endswith((".jpg", ".jpeg")):
            img.save(path, "JPEG", quality=load_settings().get("jpeg_quality", 92))
        else:
            img.save(path, "PNG")
        self.status("已保存：" + path)
        if path.lower().endswith((".png", ".jpg", ".jpeg")) and self.on_history:
            self.on_history()

    def save_history(self):
        path = SHOT_DIR / stamp_name("png", self.source_title)
        self.final_image().save(path, "PNG")
        self.status("已存入本地历史：" + path.name)
        if self.on_history:
            self.on_history()

    def pin_image(self):
        if self.on_pin:
            self.on_pin(self.final_image())
        self.status("已贴图到桌面，可拖动 / 滚轮缩放 / 双击关闭")

    def beautify_image(self):
        """打开一键美化窗口：圆角 / 阴影 / 渐变背景 / 边距，可复制、保存、贴图"""
        from .beautify import BeautifyWindow
        if getattr(self, "_beautify", None) is not None:
            try:
                if self._beautify.win.winfo_exists():
                    self._beautify.win.lift()
                    return
            except Exception:
                pass
        self._beautify = BeautifyWindow(
            self.master, self.final_image(), on_pin=self.on_pin,
            on_history=self.on_history, source_title=self.source_title,
            on_closed=lambda: setattr(self, "_beautify", None),
        )
        self.status("已打开一键美化：调好圆角 / 阴影 / 背景后，可复制、保存或贴图")

    def _on_double(self, e):
        p = self._canvas_pos(e)
        if self._handle_hit(p):
            return
        ann = self._find_hit(p)
        if ann:
            self.select(ann)
            self.edit_selected()
        else:
            self.set_tool("text")
            self._on_down(e)

    def _on_wheel(self, e):
        ctrl = bool(e.state & 0x0004)
        alt = bool(e.state & 0x20000) or bool(e.state & 0x0008)
        # 未选中对象时滚轮直接缩放画面；选中对象时 Ctrl/Alt+滚轮缩放画面，普通滚轮缩放该对象
        if ctrl or alt or self.selected is None:
            self.zoom_by(1.12 if e.delta > 0 else 1 / 1.12)
        else:
            self.scale_selected(1.1 if e.delta > 0 else 1 / 1.1)

    def _on_pan_mark(self, e):
        self.canvas.scan_mark(e.x, e.y)

    def _on_pan_drag(self, e):
        self.canvas.scan_dragto(e.x, e.y, gain=1)

    def _on_esc(self, _=None):
        if self.crop_rect or self.selected or self.drawing or self.resizing:
            self.crop_rect = None
            self.selected = None
            self.drawing = None
            self.moving = None
            self.resizing = None
            self._resize_before = None
            self._sync_state()
            self.render()
            self.status("已取消选择")
        else:
            self.close()

    def _on_hover(self, e):
        p = self._canvas_pos(e)
        self.coord_var.set(f"{int(p[0])} , {int(p[1])}")

    def _bind_events(self):
        self.canvas.bind("<Motion>", self._on_hover)
        self.canvas.bind("<Button-1>", self._on_down)
        self.canvas.bind("<B1-Motion>", self._on_move)
        self.canvas.bind("<ButtonRelease-1>", self._on_up)
        self.canvas.bind("<Double-1>", self._on_double)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<Button-2>", self._on_pan_mark)
        self.canvas.bind("<B2-Motion>", self._on_pan_drag)
        self.win.bind("<Escape>", self._on_esc)
        self.win.bind("<KeyPress>", self._on_key)
        self.win.bind("<Configure>", self._on_win_configure)

    def _on_key(self, e):
        k = e.keysym.lower()
        ctrl = bool(e.state & 0x0004)
        if ctrl and k == "z":
            self.undo()
        elif ctrl and k == "y":
            self.redo()
        elif ctrl and k == "c":
            self.copy_image()
        elif ctrl and k == "s":
            self.save_image()
        elif ctrl and k == "d" and self.selected:
            import copy
            self.push_undo()
            clone = copy.deepcopy(self.selected)
            clone["points"] = [(x + 14, y + 14) for x, y in clone["points"]]
            self.annotations.append(clone)
            self.select(clone)
            self.status("已复制选中标注")
        elif k in ("delete", "backspace"):
            self.delete_selected()
        elif ctrl and k in ("plus", "equal", "kp_add"):
            self.zoom_by(1.15)
        elif ctrl and k in ("minus", "kp_subtract"):
            self.zoom_by(1 / 1.15)
        elif not ctrl and k == "0":
            self.set_zoom("fit")
        elif not ctrl and k == "1":
            self.set_zoom(1.0)
        elif k in ("plus", "equal", "kp_add"):
            self.scale_selected(1.12)
        elif k in ("minus", "kp_subtract"):
            self.scale_selected(1 / 1.12)
        elif k == "return" and self.selected:
            self.edit_selected()
        elif not ctrl and TOOL_KEYS.get(k):
            self.set_tool(TOOL_KEYS[k])

    def close(self):
        try:
            self.win.destroy()
        except Exception:
            pass
