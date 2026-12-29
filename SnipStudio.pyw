# -*- coding: utf-8 -*-
"""SnipStudio 桌面截屏录屏工具 · 双击启动，托盘常驻"""
import os
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from PIL import Image, ImageGrab

sys.path.insert(0, str(Path(__file__).resolve().parent))

from snipstudio.config import SHOT_DIR, VIDEO_DIR, load_settings
from snipstudio.editor import EditorWindow, copy_image_to_clipboard
from snipstudio.hotkeys import (
    Win32Shell, MENU_CAPTURE, MENU_RECORD, MENU_PIN, MENU_OUTPUT, MENU_SETTINGS, MENU_EXIT,
    MENU_HISTORY,
)
from snipstudio.overlay import SelectionOverlay, foreground_title
from snipstudio.pin import PinWindow
from snipstudio.recorder import RecorderController, RecorderPanel

APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent


class App:
    def __init__(self, root):
        self.root = root
        self.root.withdraw()
        self.settings = load_settings()
        self.editor = None
        self.panel = None
        self.history = None
        self.pins = []
        self.overlay = None
        self.recorder = RecorderController(root)

        self.shell = Win32Shell(self.dispatch, self.settings.get("hotkeys", {}))
        self.shell.start()
        self.shell.wait_ready()
        reg = self.shell.registered
        cap, rec, pin = reg.get("capture", "未注册"), reg.get("record", "未注册"), reg.get("pin", "未注册")
        self.shell.set_tip(f"SnipStudio · 截屏 {cap} / 录屏 {rec} / 贴图 {pin}")
        self._show_launch_tip(cap, rec, pin)

    def dispatch(self, channel, payload):
        self.root.after(0, lambda: self.handle(channel, payload))

    def handle(self, channel, payload):
        if channel == "hotkey":
            if payload == "capture":
                self.capture()
            elif payload == "record":
                self.toggle_record()
            elif payload == "pin":
                self.pin_recent()
        elif channel == "tray":
            if payload == MENU_CAPTURE:
                self.capture()
            elif payload == MENU_RECORD:
                self.toggle_record()
            elif payload == MENU_PIN:
                self.pin_recent()
            elif payload == MENU_HISTORY:
                self.show_history()
            elif payload == MENU_OUTPUT:
                subprocess.Popen(["explorer", str(SHOT_DIR)])
            elif payload == MENU_SETTINGS:
                self.show_settings()
            elif payload == MENU_EXIT:
                self.quit()

    def capture(self):
        if self.overlay is not None:
            return
        self.capture_title = foreground_title()  # 截屏前的源窗口标题，用于智能命名
        self.overlay = SelectionOverlay(self.root, self._on_selected)
        # 窗口关闭后清理引用
        self.root.after(150, self._clear_overlay)

    def _clear_overlay(self):
        if self.overlay is not None and not self.overlay.win.winfo_exists():
            self.overlay = None

    def _on_selected(self, bbox):
        self.overlay = None
        if not bbox:
            return
        try:
            img = ImageGrab.grab(bbox=bbox, all_screens=True)
            if self.settings.get("auto_save_history", True):
                try:
                    from snipstudio.editor import stamp_name
                    path = SHOT_DIR / stamp_name("png", getattr(self, "capture_title", ""))
                    img.save(path, "PNG")
                    self.on_history()
                except Exception:
                    pass
            if self.settings.get("auto_copy", True):
                copy_image_to_clipboard(img)
                self.shell.set_tip("SnipStudio · 截图已自动复制到剪贴板，可直接粘贴")
            self.open_editor(img)
        except Exception as e:
            self._tip("截屏失败：" + str(e))

    def open_editor(self, img, source_title=None):
        if self.editor is not None:
            try:
                self.editor.close()
            except Exception:
                pass
        title = getattr(self, "capture_title", "") if source_title is None else source_title
        self.editor = EditorWindow(self.root, img, on_pin=self.pin_image, on_history=self.on_history,
                                   source_title=title)

    def pin_image(self, img):
        try:
            self.pins.append(PinWindow(self.root, img))
        except Exception as e:
            self._tip("贴图失败：" + str(e))

    def pin_recent(self):
        files = sorted(SHOT_DIR.glob("*.png"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not files:
            self._tip("还没有历史截图，先按 F1 截一张吧")
            return
        try:
            with Image.open(files[0]) as im:
                self.pin_image(im.copy())
        except Exception as e:
            self._tip("打开最近截图失败：" + str(e))

    def on_history(self):
        self.shell.set_tip("SnipStudio · 截图已存入历史 · 托盘右键可查看")
        if self.history is not None:
            try:
                if self.history.win.winfo_exists():
                    self.history.rebuild()
                    return
            except Exception:
                pass
            self.history = None

    def show_history(self):
        from snipstudio.history import HistoryWindow
        if self.history is not None:
            try:
                if self.history.win.winfo_exists():
                    self.history.win.lift()
                    self.history.rebuild()
                    return
            except Exception:
                pass
        self.history = HistoryWindow(
            self.root, on_open_editor=lambda img, title="": self.open_editor(img, title),
            on_pin=self.pin_image, on_tip=self._tip,
            on_closed=lambda: setattr(self, "history", None),
        )

    def toggle_record(self):
        if self.recorder.recording:
            self.recorder.stop()
            return
        if self.panel is None:
            self.panel = RecorderPanel(self.root, self.recorder, on_closed=self._panel_closed)
        else:
            try:
                self.panel.win.lift()
                self.panel.win.deiconify()
            except Exception:
                self.panel = RecorderPanel(self.root, self.recorder, on_closed=self._panel_closed)

    def _panel_closed(self):
        self.panel = None

    def show_settings(self):
        win = tk.Toplevel(self.root)
        win.title("SnipStudio 设置")
        win.attributes("-topmost", True)
        win.geometry("400x470+300+160")
        win.configure(bg="#f1f5f9")
        win.resizable(False, False)

        top = tk.Frame(win, bg="#111827", height=50)
        top.pack(fill="x")
        top.pack_propagate(False)
        tk.Label(top, text="◆  SnipStudio · 设置", bg="#111827", fg="#ffffff",
                 font=("Microsoft YaHei UI", 11, "bold")).pack(side="left", padx=14)
        tk.Button(top, text="关闭", command=win.destroy, relief="flat", bd=0, width=7,
                  bg="#1f2937", fg="#cbd5e1", activebackground="#334155",
                  font=("Microsoft YaHei UI", 9), cursor="hand2", pady=4).pack(side="right", padx=10)

        card = tk.Frame(win, bg="#ffffff")
        card.pack(fill="both", expand=True, padx=12, pady=12)

        def section(text, hint=None):
            tk.Label(card, text=text, bg="#ffffff", fg="#334155", anchor="w",
                     font=("Microsoft YaHei UI", 9, "bold")).pack(fill="x", padx=12, pady=(12, 4))
            if hint:
                tk.Label(card, text=hint, bg="#ffffff", fg="#94a3b8", anchor="w",
                         font=("Microsoft YaHei UI", 8)).pack(fill="x", padx=12)

        section("全局快捷键", "支持 F1~F12 或 Alt+Shift+S；注册冲突自动回退；修改后重启生效")
        vars_ = {}
        for key, label in (("capture", "框选截屏"), ("record", "录屏"), ("pin", "贴图")):
            row = tk.Frame(card, bg="#ffffff")
            row.pack(fill="x", padx=12, pady=3)
            tk.Label(row, text=label, bg="#ffffff", fg="#475569", width=10, anchor="w",
                     font=("Microsoft YaHei UI", 9)).pack(side="left")
            v = tk.StringVar(value=self.settings["hotkeys"].get(key, ""))
            tk.Entry(row, textvariable=v, width=18, relief="solid", bd=1,
                     font=("Microsoft YaHei UI", 9)).pack(side="right")
            vars_[key] = v
        actual = self.shell.registered
        tk.Label(card, text="当前生效：" + " / ".join(f"{k} {actual.get(k, '未注册')}"
                                                    for k in ("capture", "record", "pin")),
                bg="#ffffff", fg="#2563eb", anchor="w",
                font=("Microsoft YaHei UI", 8)).pack(fill="x", padx=12, pady=(4, 0))

        section("智能动作")
        auto_copy = tk.BooleanVar(value=self.settings.get("auto_copy", True))
        auto_hist = tk.BooleanVar(value=self.settings.get("auto_save_history", True))
        smart_name = tk.BooleanVar(value=self.settings.get("smart_name", True))
        for text, var in (("截屏后自动复制到剪贴板", auto_copy),
                          ("截屏后自动存入本地历史", auto_hist),
                          ("按源窗口标题智能命名文件", smart_name)):
            tk.Checkbutton(card, text=text, variable=var, bg="#ffffff", anchor="w",
                           font=("Microsoft YaHei UI", 9)).pack(fill="x", padx=12)

        section("本地文件")
        row2 = tk.Frame(card, bg="#ffffff")
        row2.pack(fill="x", padx=12, pady=4)
        tk.Button(row2, text="截图历史", command=self.show_history, relief="flat", bg="#f1f5f9",
                  font=("Microsoft YaHei UI", 9), cursor="hand2", width=12).pack(side="left")
        tk.Button(row2, text="输出文件夹", command=lambda: subprocess.Popen(["explorer", str(SHOT_DIR)]),
                  relief="flat", bg="#f1f5f9", font=("Microsoft YaHei UI", 9),
                  cursor="hand2", width=12).pack(side="left", padx=8)

        def save():
            self.settings["hotkeys"] = {k: v.get().strip() for k, v in vars_.items()}
            self.settings["auto_copy"] = bool(auto_copy.get())
            self.settings["auto_save_history"] = bool(auto_hist.get())
            self.settings["smart_name"] = bool(smart_name.get())
            from snipstudio.config import save_settings
            save_settings(self.settings)
            win.destroy()
            self._tip("设置已保存；快捷键重启后生效，其余立即生效")

        tk.Button(win, text="保存设置", command=save, bg="#2563eb", fg="#fff", relief="flat",
                  font=("Microsoft YaHei UI", 9, "bold"), cursor="hand2", pady=8).pack(
                      fill="x", padx=12, pady=(0, 12))

    def _show_launch_tip(self, cap="F1", rec="F2", pin="F3"):
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        win.geometry(f"400x86+{sw - 420}+{sh - 120}")
        tk.Label(win, text="SnipStudio 已启动 · 左键托盘即可截屏", bg="#0f172a", fg="#ffffff",
                 font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w", padx=14, pady=(10, 2))
        tk.Label(win, text=f"截屏 {cap} · 录屏 {rec} · 贴图 {pin}", bg="#0f172a", fg="#cbd5e1",
                 font=("Microsoft YaHei UI", 9)).pack(anchor="w", padx=14)
        win.after(4500, lambda: win.destroy())

    def _tip(self, text):
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        win.geometry(f"380x54+{sw - 400}+{sh - 90}")
        tk.Label(win, text=text, bg="#0f172a", fg="#ffffff",
                 font=("Microsoft YaHei UI", 9)).pack(fill="both", expand=True, padx=12)
        win.after(3500, lambda: win.destroy())

    def quit(self):
        try:
            self.shell.shutdown()
        except Exception:
            pass
        try:
            self.root.quit()
        except Exception:
            pass


def main():
    try:
        root = tk.Tk()
        root.withdraw()
        app = App(root)
        root.mainloop()
    except Exception:
        import traceback
        from snipstudio.config import DATA_DIR
        try:
            (DATA_DIR / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main()
