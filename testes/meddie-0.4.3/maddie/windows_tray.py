"""Bandeja e atalho via Win32. A thread nativa só fala com o Tk por eventos."""

from __future__ import annotations

import ctypes as C
import queue
import sys
import threading
from ctypes import wintypes as W

from . import __version__

HOTKEY_TEXT = "Ctrl+Alt+M"
WM_HOTKEY = 0x0312
WM_RBUTTONUP = 0x0205
WM_LBUTTONUP = 0x0202
NIN_BALLOONUSERCLICK = 0x0405
TRAY_EVENT, SHOW_BALLOON, STOP = 0x8001, 0x8002, 0x8003
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 1, 2, 4, 16


class WindowsTray:
    def __init__(self, emit):
        self.emit = emit
        self._messages: queue.SimpleQueue[tuple[str, str, str]] = queue.SimpleQueue()
        self._post = None
        self._window = None
        self._thread = None
        self._stopping = threading.Event()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="meddie-bandeja", daemon=True)
        self._thread.start()

    def notify(self, title: str, message: str, *, event: str = "desktop_notice") -> None:
        if self._post and self._window:
            self._messages.put((title, message, event))
            self._post(self._window, SHOW_BALLOON, 0, 0)

    def stop(self) -> None:
        self._stopping.set()
        if self._post and self._window:
            self._post(self._window, STOP, 0, 0)
        if self._thread:
            self._thread.join(timeout=0.25)

    def _run(self) -> None:
        try:
            if sys.platform != "win32":
                raise OSError("O protótipo de bandeja requer Windows.")
            self._message_loop()
        except Exception as exc:
            self.emit("desktop_error", f"Bandeja indisponível: {exc}")

    def _message_loop(self) -> None:
        user, kernel, shell = C.windll.user32, C.windll.kernel32, C.windll.shell32

        def api(lib, name, result, *types):
            func = getattr(lib, name)
            func.restype, func.argtypes = result, types
            return func

        result = C.c_ssize_t
        wndproc = C.WINFUNCTYPE(result, W.HWND, W.UINT, W.WPARAM, W.LPARAM)

        class WindowClass(C.Structure):
            _fields_ = [
                ("style", W.UINT), ("proc", wndproc), ("extra_class", C.c_int),
                ("extra_window", C.c_int), ("instance", W.HINSTANCE), ("icon", W.HICON),
                ("cursor", W.HANDLE), ("background", W.HBRUSH), ("menu_name", W.LPCWSTR),
                ("class_name", W.LPCWSTR),
            ]

        class IconData(C.Structure):
            _fields_ = [
                ("size", W.DWORD), ("window", W.HWND), ("id", W.UINT), ("flags", W.UINT),
                ("callback", W.UINT), ("icon", W.HICON), ("tooltip", W.WCHAR * 128),
                ("state", W.DWORD), ("state_mask", W.DWORD), ("body", W.WCHAR * 256),
                ("timeout_or_version", W.UINT), ("title", W.WCHAR * 64),
                ("info_flags", W.DWORD), ("guid", W.BYTE * 16), ("balloon_icon", W.HICON),
            ]

        notify = api(shell, "Shell_NotifyIconW", W.BOOL, W.DWORD, C.POINTER(IconData))
        default = api(user, "DefWindowProcW", result, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
        self._post = api(user, "PostMessageW", W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
        register = api(user, "RegisterClassW", W.ATOM, C.POINTER(WindowClass))
        unregister = api(user, "UnregisterClassW", W.BOOL, W.LPCWSTR, W.HINSTANCE)
        create = api(user, "CreateWindowExW", W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD,
                     C.c_int, C.c_int, C.c_int, C.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID)
        destroy = api(user, "DestroyWindow", W.BOOL, W.HWND)
        hotkey = api(user, "RegisterHotKey", W.BOOL, W.HWND, C.c_int, W.UINT, W.UINT)
        unhotkey = api(user, "UnregisterHotKey", W.BOOL, W.HWND, C.c_int)
        get_message = api(user, "GetMessageW", C.c_int, C.POINTER(W.MSG), W.HWND, W.UINT, W.UINT)
        dispatch = api(user, "DispatchMessageW", result, C.POINTER(W.MSG))
        quit_loop = api(user, "PostQuitMessage", None, C.c_int)
        get_instance = api(kernel, "GetModuleHandleW", W.HINSTANCE, W.LPCWSTR)
        load_icon = api(user, "LoadIconW", W.HICON, W.HINSTANCE, C.c_void_p)
        add_menu = api(user, "AppendMenuW", W.BOOL, W.HMENU, W.UINT, C.c_size_t, W.LPCWSTR)
        make_menu = api(user, "CreatePopupMenu", W.HMENU)
        drop_menu = api(user, "DestroyMenu", W.BOOL, W.HMENU)
        cursor = api(user, "GetCursorPos", W.BOOL, C.POINTER(W.POINT))
        foreground = api(user, "SetForegroundWindow", W.BOOL, W.HWND)
        track = api(user, "TrackPopupMenu", W.BOOL, W.HMENU, W.UINT, C.c_int, C.c_int,
                    C.c_int, W.HWND, W.LPVOID)
        register_message = api(user, "RegisterWindowMessageW", W.UINT, W.LPCWSTR)
        taskbar = register_message("TaskbarCreated")

        data = IconData()
        data.size, data.id = C.sizeof(data), 1
        data.callback, data.icon = TRAY_EVENT, load_icon(None, 32512)  # IDI_APPLICATION
        data.tooltip = f"Meddie {__version__} · {HOTKEY_TEXT}"
        icon_added = hotkey_added = False
        balloon_event = "desktop_notice"

        def add_icon():
            data.flags = NIF_ICON | NIF_MESSAGE | NIF_TIP
            return bool(notify(NIM_ADD, C.byref(data)))

        def popup(hwnd):
            menu = make_menu()
            if not menu:
                return
            try:
                commands = [(1, "Abrir Meddie", "desktop_open"),
                            (2, "Ver documentos novos", "desktop_notice"),
                            (3, "Escolher pasta", "desktop_choose"),
                            (4, "Abrir pasta monitorada", "desktop_folder"),
                            (5, f"Sair da Meddie {__version__}", "desktop_exit")]
                for number, title, _ in commands:
                    add_menu(menu, 0, number, title)
                point = W.POINT()
                cursor(C.byref(point))
                foreground(hwnd)
                clicked = track(menu, 0x0102, point.x, point.y, 0, hwnd, None)
                self._post(hwnd, 0, 0, 0)
                for number, _, event in commands:
                    if number == clicked:
                        self.emit(event, None)
                        break
            finally:
                drop_menu(menu)

        @wndproc
        def receive(hwnd, message, wp, lp):
            nonlocal icon_added, balloon_event
            if message == WM_HOTKEY:
                self.emit("desktop_open", None)
            elif message == TRAY_EVENT:
                if lp == WM_LBUTTONUP:
                    self.emit("desktop_open", None)
                elif lp == WM_RBUTTONUP:
                    popup(hwnd)
                elif lp == NIN_BALLOONUSERCLICK:
                    self.emit(balloon_event, None)
            elif message == SHOW_BALLOON:
                try:
                    title, body, event = self._messages.get_nowait()
                except queue.Empty:
                    return 0
                data.flags = NIF_INFO
                data.title, data.body = title[:63], body[:255]
                data.info_flags = 0x11  # NIIF_INFO | NIIF_NOSOUND
                if notify(NIM_MODIFY, C.byref(data)):
                    balloon_event = event
            elif message == STOP:
                quit_loop(0)
            elif taskbar and message == taskbar:
                icon_added = add_icon()
                self.emit("desktop_ready", (icon_added, hotkey_added))
            else:
                return default(hwnd, message, wp, lp)
            return 0

        instance = get_instance(None)
        class_name = f"Meddie042_{id(self)}"
        cls = WindowClass(proc=receive, instance=instance, class_name=class_name)
        if not register(C.byref(cls)):
            raise C.WinError()
        try:
            self._window = data.window = create(0, class_name, f"Meddie {__version__}",
                                                0, 0, 0, 0, 0, None, None, instance, None)
            if not self._window:
                raise C.WinError()
            if self._stopping.is_set():
                return
            icon_added = add_icon()
            hotkey_added = bool(hotkey(self._window, 1, 0x4003, ord("M")))  # MOD_NOREPEAT | Ctrl+Alt
            self.emit("desktop_ready", (icon_added, hotkey_added))
            msg = W.MSG()
            while (received := get_message(C.byref(msg), None, 0, 0)) > 0:
                dispatch(C.byref(msg))
            if received < 0:
                raise C.WinError()
        finally:
            if self._window:
                if hotkey_added:
                    unhotkey(self._window, 1)
                if icon_added:
                    notify(NIM_DELETE, C.byref(data))
                destroy(self._window)
                self._window = None
            unregister(class_name, instance)
