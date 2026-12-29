# -*- coding: utf-8 -*-
"""桌面录屏：ffmpeg gdigrab 录制全屏/选区为 MP4（本地保存）"""
import os
import re
import subprocess
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog
from PIL import ImageGrab

from .config import VIDEO_DIR, ffmpeg_path
from .overlay import SelectionOverlay, virtual_bbox


def even(n):
    n = int(n)
    return n - (n % 2)


def stamp_video():
    return "SnipStudio-录屏-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".mp4"


def analyze_freezes(video_path, callback, master):
    """后台用 ffmpeg freezedetect 找静止片段；只在主线程轮询结果，不跨线程碰 Tk"""
    box = {"done": False, "segs": [], "total": 0.0}

    def work():
        try:
            exe = ffmpeg_path()
            if exe and Path(video_path).exists():
                cmd = [exe, "-hide_banner", "-nostats", "-i", video_path,
                       "-vf", "freezedetect=n=-50dB:d=1.5", "-an", "-f", "null", "-"]
                r = subprocess.run(cmd, capture_output=True, timeout=120,
                                    creationflags=0x08000000)
                txt = r.stderr.decode("utf-8", "ignore")
                starts = [float(v) for v in re.findall(r"freeze_start:\s*([\d.]+)", txt)]
                ends = [float(v) for v in re.findall(r"freeze_end:\s*([\d.]+)", txt)]
                dm = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", txt)
                dur = (int(dm.group(1)) * 3600 + int(dm.group(2)) * 60 + float(dm.group(3))) if dm else 0.0
                # 静止持续到片尾时 ffmpeg 只给 freeze_start，用总时长补一个 end
                while len(ends) < len(starts) and dur > 0:
                    ends.append(dur)
                pairs = list(zip(starts, ends))
                box["segs"] = pairs
                box["total"] = sum(max(0.0, e - s) for s, e in pairs)
        except Exception:
            pass
        box["done"] = True

    def poll():
        if not box["done"]:
            master.after(150, poll)
            return
        try:
            callback(box["segs"], box["total"])
        except Exception:
            pass

    threading.Thread(target=work, daemon=True, name="SnipStudioFreezeDetect").start()
    master.after(150, poll)


class RecorderController:
    def __init__(self, master):
        self.master = master
        self.proc = None
        self.output = None
        self.recording = False
        self.started_at = 0
        self.region = None
        self.fps = 30
        self.countdown = 3
        self.countdown_win = None
        self.on_state = None

    def set_on_state(self, fn):
        self.on_state = fn

    def _notify(self):
        if self.on_state:
            self.on_state(self.recording)

    def start(self, region=None, fps=30, countdown=3, after_done=None):
        if self.recording:
            return
        self.region = region or virtual_bbox()
        self.fps = int(fps)
        self.countdown = int(countdown)
        self.after_done = after_done
        if self.countdown > 0:
            self._run_countdown(self.countdown)
        else:
            self._launch()

    def _run_countdown(self, sec):
        self.countdown_win = tk.Toplevel(self.master)
        self.countdown_win.overrideredirect(True)
        self.countdown_win.attributes("-topmost", True)
        sw = self.master.winfo_screenwidth()
        sh = self.master.winfo_screenheight()
        self.countdown_win.geometry(f"240x180+{(sw - 240)//2}+{(sh - 180)//2}")
        frame = tk.Frame(self.countdown_win, bg="#0f172a", highlightthickness=2,
                         highlightbackground="#3b82f6")
        frame.pack(fill="both", expand=True)
        self.cd_var = tk.StringVar(value=str(sec))
        tk.Label(frame, textvariable=self.cd_var, fg="#ffffff", bg="#0f172a",
                 font=("Microsoft YaHei UI", 56, "bold")).pack(expand=True)
        tk.Label(frame, text="秒后开始录制", fg="#94a3b8", bg="#0f172a",
                 font=("Microsoft YaHei UI", 11)).pack(pady=(0, 18))

        def tick(left):
            if left <= 0:
                try:
                    self.countdown_win.destroy()
                except Exception:
                    pass
                self.countdown_win = None
                self._launch()
                return
            self.cd_var.set(str(left))
            self.countdown_win.after(1000, lambda: tick(left - 1))

        tick(sec)

    def _launch(self):
        exe = ffmpeg_path()
        if not exe:
            if self.after_done:
                self.after_done(None, "未找到 ffmpeg 录屏引擎")
            return
        x0, y0, x1, y1 = self.region
        x0, y0 = even(max(0, x0)), even(max(0, y0))
        w, h = even(x1 - x0), even(y1 - y0)
        if w < 20 or h < 20:
            if self.after_done:
                self.after_done(None, "录制区域太小")
            return
        self.output = str(VIDEO_DIR / stamp_video())
        cmd = [
            exe, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "gdigrab", "-framerate", str(self.fps),
            "-offset_x", str(x0), "-offset_y", str(y0),
            "-video_size", f"{w}x{h}", "-draw_mouse", "1",
            "-i", "desktop", "-c:v", "libx264", "-preset", "ultrafast",
            "-crf", "23", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            self.output,
        ]
        try:
            self.proc = subprocess.Popen(
                cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE, creationflags=0x08000000
            )
            self.recording = True
            self.started_at = datetime.now()
            self._notify()
            if self.after_done:
                self.after_done(self.output, None)
        except Exception as e:
            self.recording = False
            if self.after_done:
                self.after_done(None, str(e))

    def stop(self):
        if not self.recording or not self.proc:
            return None, None
        self.recording = False
        try:
            self.proc.stdin.write(b"q\n")
            self.proc.stdin.flush()
            self.proc.wait(timeout=12)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass
        try:
            err = self.proc.stderr.read().decode("utf-8", errors="ignore")
        except Exception:
            err = ""
        self.proc = None
        self._notify()
        if self.output and os.path.exists(self.output) and os.path.getsize(self.output) > 1024:
            result = (self.output, None)
        else:
            result = (None, err or "未生成有效视频文件，请重试")
        if getattr(self, "after_done", None):
            self.after_done(result[0], result[1])
        return result


class RecorderPanel:
    def __init__(self, master, controller: RecorderController, on_closed=None):
        self.master = master
        self.ctrl = controller
        self.on_closed = on_closed
        self.region = None
        self.ctrl.set_on_state(self._on_state)

        self.win = tk.Toplevel(master)
        self.win.title("SnipStudio 录屏")
        self.win.attributes("-topmost", True)
        self.win.configure(bg="#f1f5f9")
        self.win.geometry("400x400+100+100")
        self.win.resizable(False, False)
        self.win.protocol("WM_DELETE_WINDOW", self.close)

        top = tk.Frame(self.win, bg="#111827", height=52)
        top.pack(fill="x")
        top.pack_propagate(False)
        tk.Label(top, text="◆  SnipStudio · 录屏", bg="#111827", fg="#ffffff",
                 font=("Microsoft YaHei UI", 11, "bold")).pack(side="left", padx=14)
        tk.Button(top, text="关闭", command=self.close, relief="flat", bd=0, width=7,
                  bg="#1f2937", fg="#cbd5e1", activebackground="#334155",
                  font=("Microsoft YaHei UI", 9), cursor="hand2", pady=4).pack(side="right", padx=10)

        card = tk.Frame(self.win, bg="#ffffff")
        card.pack(fill="both", expand=True, padx=12, pady=12)

        row = tk.Frame(card, bg="#ffffff")
        row.pack(fill="x", padx=12, pady=(12, 6))
        tk.Label(row, text="录制范围", bg="#ffffff", fg="#334155", font=("Microsoft YaHei UI", 9)).pack(side="left")
        self.scope_var = tk.StringVar(value="全屏（多显示器）")
        tk.OptionMenu(row, self.scope_var, "全屏（多显示器）", "自定义选区").pack(side="right")
        tk.Button(card, text="重新框选录制区域", command=self.pick_region, relief="flat",
                  bg="#f1f5f9", fg="#2563eb", font=("Microsoft YaHei UI", 9),
                  cursor="hand2").pack(fill="x", padx=12, pady=(0, 6))

        row2 = tk.Frame(card, bg="#ffffff")
        row2.pack(fill="x", padx=12, pady=6)
        tk.Label(row2, text="帧率", bg="#ffffff", fg="#334155", font=("Microsoft YaHei UI", 9)).pack(side="left")
        self.fps_var = tk.StringVar(value="30")
        tk.OptionMenu(row2, self.fps_var, "24", "30", "60").pack(side="left", padx=8)
        tk.Label(row2, text="倒计时", bg="#ffffff", fg="#334155", font=("Microsoft YaHei UI", 9)).pack(side="left", padx=(18, 0))
        self.cd_var = tk.StringVar(value="3")
        tk.OptionMenu(row2, self.cd_var, "0", "3", "5").pack(side="right")

        self.action = tk.Button(card, text="开始录制", command=self.toggle, bg="#2563eb",
                                fg="#ffffff", relief="flat", font=("Microsoft YaHei UI", 10, "bold"),
                                cursor="hand2", pady=9)
        self.action.pack(fill="x", padx=12, pady=12)

        self.info_var = tk.StringVar(value="按热键可随时开始 / 停止录制")
        tk.Label(card, textvariable=self.info_var, bg="#ffffff", fg="#64748b", anchor="w",
                font=("Microsoft YaHei UI", 9)).pack(fill="x", padx=12)
        self.advice_var = tk.StringVar(value="录完会自动分析静止片段，给剪辑建议")
        tk.Label(card, textvariable=self.advice_var, bg="#ffffff", fg="#2563eb", anchor="w",
                wraplength=350, justify="left", font=("Microsoft YaHei UI", 8)).pack(fill="x", padx=12, pady=(4, 0))

        tk.Button(card, text="打开录屏文件夹", command=self.open_folder, relief="flat",
                  bg="#f1f5f9", font=("Microsoft YaHei UI", 9), cursor="hand2").pack(fill="x", padx=12, pady=(10, 6))
        tk.Label(card, text="仅本机录制，不上传；请勿录账号密码与聊天记录。\n成片先自己看 1 遍再发。",
                 bg="#ffffff", fg="#94a3b8", justify="left", anchor="w",
                 font=("Microsoft YaHei UI", 8)).pack(fill="x", padx=12, pady=(0, 8))

        self.timer_job = None

    def pick_region(self):
        self.win.withdraw()
        SelectionOverlay(self.master, self._got_region,
                         title="悬停识别窗口 · 单击录该窗口 · 拖拽自定义区域 · Esc 取消")

    def _got_region(self, bbox):
        self.region = bbox
        if bbox:
            self.scope_var.set("自定义选区")
            self.info_var.set(f"录制区域：{bbox[2]-bbox[0]} × {bbox[3]-bbox[1]} px")
        self.win.deiconify()

    def toggle(self):
        if self.ctrl.recording:
            self.ctrl.stop()
            return
        region = self.region if self.scope_var.get() == "自定义选区" else None
        self.win.withdraw()
        self.ctrl.start(region=region, fps=int(self.fps_var.get()),
                        countdown=int(self.cd_var.get()), after_done=self._on_done)

    def _on_state(self, recording):
        if recording:
            self.action.config(text="停止并保存", bg="#dc2626")
            self._tick()
        else:
            self.action.config(text="开始录制", bg="#2563eb")
            if self.timer_job:
                self.win.after_cancel(self.timer_job)
                self.timer_job = None

    def _tick(self):
        if not self.ctrl.recording:
            return
        sec = int((datetime.now() - self.ctrl.started_at).total_seconds())
        self.info_var.set(f"录制中 {sec // 60:02d}:{sec % 60:02d} · 按 F2 停止并保存")
        self.timer_job = self.win.after(500, self._tick)

    def _on_done(self, path, err):
        if self.ctrl.recording:
            return  # 刚启动录制，控制面板保持隐藏以免入镜
        self.win.deiconify()
        self.win.lift()
        if err:
            self.info_var.set("录制失败：" + err)
            self.advice_var.set("检查录制区域与 ffmpeg 后重试")
        elif path:
            self.info_var.set("已保存：" + Path(path).name)
            self.advice_var.set("正在分析静止片段…")
            analyze_freezes(path, self._on_freezes, self.win)

    def _on_freezes(self, segs, total):
        try:
            if not self.win.winfo_exists():
                return
        except Exception:
            return
        if not segs:
            self.advice_var.set("画面全程有变化，无需剪静止段；成片先自己看 1 遍再发")
        else:
            self.advice_var.set(f"检测到 {len(segs)} 段静止画面（约 {total:.1f} 秒），建议剪掉后再发")

    def open_folder(self):
        import subprocess
        VIDEO_DIR.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(["explorer", str(VIDEO_DIR)])

    def close(self):
        if self.ctrl.recording:
            self.ctrl.stop()
        try:
            self.win.destroy()
        except Exception:
            pass
        if self.on_closed:
            self.on_closed()
