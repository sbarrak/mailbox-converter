"""Receive Explorer file drops on the Tk top-level window on Windows x64."""
import ctypes as c
from ctypes import wintypes as w


def enable(window, accept):
    shell = c.windll.shell32
    common = c.windll.comctl32
    user = c.windll.user32
    window.update_idletasks()
    user.GetAncestor.argtypes = [w.HWND, w.UINT]
    user.GetAncestor.restype = w.HWND
    hwnd = user.GetAncestor(window.winfo_id(), 2)
    proc = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM,
                         c.c_size_t, c.c_size_t)
    common.DefSubclassProc.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    common.DefSubclassProc.restype = c.c_ssize_t
    common.SetWindowSubclass.argtypes = [w.HWND, proc, c.c_size_t, c.c_size_t]
    shell.DragAcceptFiles.argtypes = [w.HWND, w.BOOL]
    shell.DragQueryFileW.argtypes = [w.HANDLE, w.UINT, w.LPWSTR, w.UINT]
    shell.DragFinish.argtypes = [w.HANDLE]

    @proc
    def receive(handle, message, wp, lp, ident, data):
        if message != 0x0233:  # WM_DROPFILES
            return common.DefSubclassProc(handle, message, wp, lp)
        try:
            files = []
            for index in range(shell.DragQueryFileW(wp, 0xffffffff, None, 0)):
                size = shell.DragQueryFileW(wp, index, None, 0) + 1
                buf = c.create_unicode_buffer(size)
                if not shell.DragQueryFileW(wp, index, buf, size):
                    return 0
                files.append(buf.value)
            window.after_idle(accept, files)
        finally:
            shell.DragFinish(wp)
        return 0

    window.drop_callback = receive
    if not common.SetWindowSubclass(hwnd, receive, 1, 0):
        return False
    shell.DragAcceptFiles(hwnd, True)
    return True
