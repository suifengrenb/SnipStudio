# -*- coding: utf-8 -*-
"""Win32 全局热键与系统托盘（后台消息线程，回调切回 tkinter 主线程）"""
import threading
import win32api
import win32con
import win32gui

from .config import ICON_FILE

VK = {
    "F1": 0x70, "F2": 0x71, "F3": 0x72, "F4": 0x73,
    "F5": 0x74, "F6": 0x75, "F7": 0x76, "F8": 0x77,
    "F9": 0x78, "F10": 0x79, "F11": 0x7A, "F12": 0x7B,
}

MENU_CAPTURE = 1001
MENU_RECORD = 1002
MENU_PIN = 1003
MENU_OUTPUT = 1004
MENU_SETTINGS = 1005
MENU_EXIT = 1006
MENU_HISTORY = 1007

WM_TRAY = win32con.WM_APP + 1


def _parse_hotkey(name: str):
    """返回 (modifiers, vk)，支持 F1~F12 与 Alt+S 形式"""
    if not name:
        return None
    parts = [p.strip().upper() for p in name.split("+")]
    key = parts[-1]
    mod = 0
    for p in parts[:-1]:
        if p in ("ALT", "A"):
            mod |= win32con.MOD_ALT
        elif p in ("CTRL", "CONTROL"):
            mod |= win32con.MOD_CONTROL
        elif p in ("SHIFT", "S"):
            mod |= win32con.MOD_SHIFT
        elif p in ("WIN", "SUPER"):
            mod |= win32con.MOD_WIN
    if key in VK:
        return mod, VK[key]
    if len(key) == 1 and key.isalnum():
        return mod, ord(key)
    return None


class Win32Shell(threading.Thread):
    daemon = True

    def __init__(self, dispatch, hotkey_map: dict):
        super().__init__(name="SnipStudioWin32")
        self.dispatch = dispatch  # fn(channel, payload)，内部用 root.after 切主线程
        self.hotkey_map = hotkey_map
        self.hwnd = None
        self.registered = {}
        self._ready = threading.Event()

    def run(self):
        wc = win32gui.WNDCLASS()
        wc.hInstance = win32api.GetModuleHandle(None)
        wc.lpszClassName = "SnipStudioMessageWindow"
        wc.lpfnWndProc = {
            win32con.WM_HOTKEY: self._on_hotkey,
            WM_TRAY: self._on_tray,
            win32con.WM_DESTROY: self._on_destroy,
        }
        try:
            win32gui.RegisterClass(wc)
        except win32gui.error:
            pass
        self.hwnd = win32gui.CreateWindow(
            wc.lpszClassName, "SnipStudio", 0, 0, 0, 0, 0, 0, 0, wc.hInstance, None
        )
        self._register_hotkeys()
        self._add_tray()
        self._ready.set()
        win32gui.PumpMessages()

    def wait_ready(self, timeout=3):
        return self._ready.wait(timeout)

    def _register_hotkeys(self):
        self.registered.clear()
        for channel, name in self.hotkey_map.items():
            hid = {"capture": 101, "record": 102, "pin": 103}.get(channel)
            if hid is None:
                continue
            parsed = _parse_hotkey(name)
            if not parsed:
                continue
            mod, vk = parsed
            try:
                win32gui.RegisterHotKey(self.hwnd, hid, mod, vk)
                self.registered[channel] = name
            except win32api.error:
                # 冲突时回退到 Alt+Shift+字母
                fallback = {"capture": "ALT+SHIFT+S", "record": "ALT+SHIFT+R", "pin": "ALT+SHIFT+P"}[channel]
                fb = _parse_hotkey(fallback)
                try:
                    win32gui.RegisterHotKey(self.hwnd, hid, fb[0], fb[1])
                    self.registered[channel] = fallback
                except win32api.error:
                    pass

    def _add_tray(self, tip="SnipStudio 截屏录屏 · 左键截屏 / F1"):
        hicon = 0
        if ICON_FILE.exists():
            try:
                hicon = win32gui.LoadImage(
                    0, str(ICON_FILE), win32gui.IMAGE_ICON, 0, 0, win32gui.LR_LOADFROMFILE
                )
            except Exception:
                hicon = 0
        flags = win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP
        try:
            win32gui.Shell_NotifyIcon(
                win32gui.NIM_ADD, (self.hwnd, 0, flags, WM_TRAY, hicon, tip)
            )
        except win32gui.error:
            pass

    def set_tip(self, tip: str):
        if self.hwnd:
            try:
                win32gui.Shell_NotifyIcon(
                    win32gui.NIM_MODIFY,
                    (self.hwnd, 0, win32gui.NIF_TIP, 0, 0, tip),
                )
            except Exception:
                pass

    def _on_hotkey(self, hwnd, msg, wparam, lparam):
        channel = {101: "capture", 102: "record", 103: "pin"}.get(wparam)
        if channel:
            self.dispatch("hotkey", channel)
        return 0

    def _on_tray(self, hwnd, msg, wparam, lparam):
        if lparam == win32con.WM_LBUTTONUP:
            self.dispatch("tray", MENU_CAPTURE)
        elif lparam == win32con.WM_RBUTTONUP:
            menu = win32gui.CreatePopupMenu()
            items = [
                (MENU_CAPTURE, "框选截屏  (" + self.registered.get("capture", "未注册") + ")"),
                (MENU_RECORD, "录屏设置  (" + self.registered.get("record", "未注册") + ")"),
                (MENU_PIN, "贴图最近截图  (" + self.registered.get("pin", "未注册") + ")"),
                (MENU_HISTORY, "截图历史"),
                (MENU_OUTPUT, "打开输出文件夹"),
                (MENU_SETTINGS, "设置"),
                (0, None),
                (MENU_EXIT, "退出"),
            ]
            for cid, label in items:
                if label is None:
                    win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
                else:
                    win32gui.AppendMenu(menu, win32con.MF_STRING, cid, label)
            pos = win32api.GetCursorPos()
            try:
                win32gui.SetForegroundWindow(self.hwnd)
            except Exception:
                pass
            cmd = win32gui.TrackPopupMenu(
                menu, win32con.TPM_LEFTALIGN | win32con.TPM_RETURNCMD,
                pos[0], pos[1], 0, self.hwnd, None
            )
            win32gui.DestroyMenu(menu)
            if cmd:
                self.dispatch("tray", cmd)
        return 0

    def _on_destroy(self, hwnd, msg, wparam, lparam):
        try:
            win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, (self.hwnd, 0))
        except Exception:
            pass
        win32gui.PostQuitMessage(0)
        return 0

    def shutdown(self):
        if self.hwnd:
            for hid in (101, 102, 103):
                try:
                    win32gui.UnregisterHotKey(self.hwnd, hid)
                except Exception:
                    pass
            try:
                win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, (self.hwnd, 0))
            except Exception:
                pass
            win32gui.PostMessage(self.hwnd, win32con.WM_CLOSE, 0, 0)
