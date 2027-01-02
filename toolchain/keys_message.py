"""The Windows message with the keys for AMOS. It runs as a program of its own, so it holds nothing up.

It stays in front of the AMOS window, and closes by itself when the command "edit" ends.
"""
import contextlib
import ctypes
import subprocess
import sys
import tomllib
from ctypes import wintypes

import projects
import settings_text

TITLE = 'Editing in AMOS'
TEXT = ('1. Amiga + S: save, and send your changes to the source in your Windows editor\n\n'
        '2. Wait a second, then F2: check for errors')
AGAIN = "Don't show this again"
CREATED, TIMER, CLICK = 0, 4, 0x466                # what Windows tells, and the message to press a button
OK, CANCEL_ALLOWED, WITH_TIMER = 1, 0x8, 0x800


class Dialog(ctypes.Structure):
    """TASKDIALOGCONFIG of Windows."""
    _pack_ = 1
    _fields_ = [('size', wintypes.UINT), ('parent', wintypes.HWND), ('instance', wintypes.HINSTANCE), ('flags', ctypes.c_int),
                ('buttons', ctypes.c_int), ('title', wintypes.LPCWSTR), ('icon', ctypes.c_void_p), ('heading', wintypes.LPCWSTR),
                ('text', wintypes.LPCWSTR), ('button_count', wintypes.UINT), ('button_list', ctypes.c_void_p), ('button', ctypes.c_int),
                ('radio_count', wintypes.UINT), ('radio_list', ctypes.c_void_p), ('radio', ctypes.c_int), ('tick', wintypes.LPCWSTR),
                ('more', wintypes.LPCWSTR), ('more_open', wintypes.LPCWSTR), ('more_closed', wintypes.LPCWSTR), ('footer_icon', ctypes.c_void_p),
                ('footer', wintypes.LPCWSTR), ('callback', ctypes.c_void_p), ('data', ctypes.c_void_p), ('width', wintypes.UINT)]


def start(pid):
    """Show the message next to the command with this process number."""
    subprocess.Popen([sys.executable, __file__, str(pid)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=subprocess.CREATE_NO_WINDOW)


def show(pid):
    """Show it until somebody clicks OK or that command ends. Return True for "Don't show this again"."""
    user, kernel = ctypes.WinDLL('user32'), ctypes.WinDLL('kernel32')
    kernel.OpenProcess.restype = wintypes.HANDLE
    user.GetForegroundWindow.restype = wintypes.HWND
    before = [user.GetForegroundWindow()]          # the window that has the keyboard now
    command = wintypes.HANDLE(kernel.OpenProcess(0x100000, False, pid))      # only to wait for its end

    @ctypes.WINFUNCTYPE(ctypes.c_long, wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t, ctypes.c_ssize_t)
    def heard(window, what, _, __, ___):
        window = wintypes.HWND(window)
        if what == CREATED:                        # at the top right, in front
            screen, own = wintypes.RECT(), wintypes.RECT()
            user.SystemParametersInfoW(0x30, 0, ctypes.byref(screen), 0)
            user.GetWindowRect(window, ctypes.byref(own))
            user.SetWindowPos(window, wintypes.HWND(-1), screen.right - (own.right - own.left) - 20, screen.top + 20, 0, 0, 0x11)
        elif what == TIMER and before and user.GetForegroundWindow() == window.value:
            user.SetForegroundWindow(wintypes.HWND(before.pop()))             # give the keyboard back, once
        elif what == TIMER and kernel.WaitForSingleObject(command, 0) != 0x102:
            user.PostMessageW(window, CLICK, OK, 0)
        return 0

    about = Dialog(size=ctypes.sizeof(Dialog), flags=CANCEL_ALLOWED | WITH_TIMER, buttons=1, title='AMOS toolchain', heading=TITLE, text=TEXT,
                   tick=AGAIN, callback=ctypes.cast(heard, ctypes.c_void_p))
    ticked = wintypes.BOOL()
    ctypes.WinDLL('comctl32').TaskDialogIndirect(ctypes.byref(about), None, None, ctypes.byref(ticked))
    return bool(ticked)


def never_again():
    text = projects.PC.read_bytes().decode('utf-8')
    old = settings_text.sections(tomllib.loads(text))
    new = settings_text.changed_text(text.replace('\r\n', '\n'), old, {**old, 'compile': {**old['compile'], 'show_keys': False}})
    file = projects.PC.with_name(projects.PC.name + '.new')
    file.write_bytes((new.replace('\n', '\r\n') if '\r\n' in text else new).encode('utf-8'))
    file.replace(projects.PC)


if __name__ == '__main__':
    if show(int(sys.argv[1])):
        with contextlib.suppress(settings_text.Wrong, OSError, ValueError):
            never_again()
