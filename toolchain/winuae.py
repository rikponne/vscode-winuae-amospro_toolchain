"""Start WinUAE, press keys, take screenshots, record video and stop it again.

WinUAE listens to a named pipe, \\\\.\\pipe\\WinUAE. It takes one command per message:
"EVT KEY_F5 1" presses F5, "EVT KEY_F5 0" releases it and "IPC_QUIT" stops WinUAE.

WinUAE gets its own settings file and folder for every run (-ini and -datapath),
so the settings of your normal WinUAE are not used and not changed.
"""
import contextlib
import ctypes
import difflib
import json
import msvcrt
import os
import re
import subprocess
import threading
import time
from ctypes import wintypes
from pathlib import Path

PIPE = r'\\.\pipe\WinUAE'
USERS = 16                                         # scripts that can use one machine at the same time
KEY_TIME = 0.1                                     # seconds a key is held down
KEY_NAMES = {'ESC': 'ESC', 'ESCAPE': 'ESC', 'TAB': 'TAB', 'CTRL': 'CTRL', 'CAPSLOCK': 'CAPS_LOCK',
             'SHIFT': 'SHIFT_LEFT', 'ALT': 'ALT_LEFT', 'LAMIGA': 'AMIGA_LEFT', 'AMIGA': 'AMIGA_RIGHT',
             'SPACE': 'SPACE', 'UP': 'CURSOR_UP', 'DOWN': 'CURSOR_DOWN', 'LEFT': 'CURSOR_LEFT',
             'RIGHT': 'CURSOR_RIGHT', 'HELP': 'HELP', 'DEL': 'DEL', 'BACKSPACE': 'BACKSPACE',
             'RETURN': 'RETURN', 'ENTER': 'ENTER', **{f'F{n}': f'F{n}' for n in range(1, 11)}}
# The joystick is in port 2, the mouse in port 1. For WinUAE the mouse buttons are the buttons of joystick 1.
BUTTONS = {'JOYUP': 'JOY2_UP', 'JOYDOWN': 'JOY2_DOWN', 'JOYLEFT': 'JOY2_LEFT', 'JOYRIGHT': 'JOY2_RIGHT',
           'JOYFIRE': 'JOY2_FIRE_BUTTON', 'JOYFIRE2': 'JOY2_2ND_BUTTON',
           'MOUSELEFT': 'JOY1_FIRE_BUTTON', 'MOUSERIGHT': 'JOY1_2ND_BUTTON'}
# Letters and digits, then the other keys of an American keyboard: plain and with Shift.
PLAIN = {c: c.upper() for c in 'abcdefghijklmnopqrstuvwxyz0123456789'}
PLAIN |= {' ': 'SPACE', '`': 'BACKQUOTE', '-': 'SUB', '=': 'EQUALS', '\\': 'BACKSLASH', '[': 'LEFTBRACKET',
          ']': 'RIGHTBRACKET', ';': 'SEMICOLON', "'": 'SINGLEQUOTE', ',': 'COMMA', '.': 'PERIOD', '/': 'DIV'}
SHIFTED = {c.upper(): c.upper() for c in 'abcdefghijklmnopqrstuvwxyz'}
SHIFTED |= {c: PLAIN[p] for c, p in zip('!@#$%^&*()~_+|{}:"<>?', "1234567890`-=\\[];',./")}

# An Amiga command that gives keys and other events to WinUAE from the inside. Source: uaecmd.s.
UAECMD = bytes.fromhex(
    '000003f3000000000000000100000000000000000000001b000003e90000001b48e73f3e244824004feffe00264f423228ff'
    '2f3c000002002f0b2f022f0a2f3cffffffff2f3c000000524eb900f0ff604fef021826002c78000443fa002270214eaefdd8'
    '2c4072024eaeff3a224e2c7800044eaefe6270004cdf7cfc4e75646f732e6c696272617279000000000003f2')

# An Amiga command that waits 1/5 second. Source: pause.s.
PAUSE = bytes.fromhex(
    '000003f3000000000000000100000000000000000000000f000003e90000000f48e700022c78000443fa002670004eaefdd8'
    '4a8067122c40720a4eaeff3a224e2c7800044eaefe6270004cdf40004e75646f732e6c69627261727900000003f2')


class WinuaeError(Exception):
    pass


class NoPicture(WinuaeError):
    """WinUAE made no screenshot, because the PC is locked. That says nothing about the program."""


# --- The machine -------------------------------------------------------------------------

def quoted(path):
    text = str(path)
    return f'"{text}"' if ',' in text or text != text.strip() else text


def folder_drive(path, name, priority):
    """A folder of the PC as an Amiga drive. The drive with the highest priority starts the Amiga."""
    return f'filesystem2=rw,X{name}:{name}:{quoted(path)},{priority}'


def disk_drive(path, device, priority=0):
    """A hard disk file. One with a partition table (RDB) uses the names in that table instead."""
    with open(path, 'rb') as f:
        shape = '0,0,0,512' if b'RDSK' in f.read(512 * 16) else '32,1,2,512'
    return f'hardfile2=rw,{device}:{quoted(path)},{shape},{priority},,uae0'


def floppy_drive(path, machine):
    """Put a floppy in DF0:. The number of drives stays as in the configuration, but there must be one."""
    values = dict(line.split('=', 1) for line in machine if '=' in line)
    drives = values.get('nr_floppies', '').strip()
    return ['floppy0type=0', f'nr_floppies={max(1, int(drives) if drives.isdigit() else 1)}'] * (
        values.get('floppy0type', '0').strip() == '-1') + [f'floppy0={path}']


def machine_lines(own_config, program, extra):
    """The configuration that you saved in WinUAE, without its disks: the scripts put their own in."""
    # The number of floppy drives stays, because every drive costs the Amiga some Chip RAM.
    drives = re.compile(r'(hardfile|filesystem|uaehf|floppy\d(?!type|sound)|statefile|config_|use_gui)', re.I)
    lines = [line for line in own_config.read_text(encoding='mbcs').splitlines() if not drives.match(line)]
    for line in lines[:]:                          # a path of the Kickstart can start at WinUAE
        name, _, path = line.partition('=')
        if name in ('kickstart_rom_file', 'kickstart_ext_rom_file') and path.startswith('.'):
            lines.append(f'{name}={(program.parent / path).resolve()}')
    return [*lines, *extra]


def configurations(program):
    """The configurations that you saved in WinUAE: [{'name', 'path', 'about'}]. The control page calls them hardware profiles."""
    places, ini = [program.parent, program.parent / 'Configurations'], program.with_name('winuae.ini')
    if os.environ.get('PUBLIC'):                   # where WinUAE keeps them after a normal installation
        places.append(Path(os.environ['PUBLIC'], 'Documents', 'Amiga Files', 'WinUAE', 'Configurations'))
    if ini.exists():
        found = re.search(r'^ConfigurationPath=(.+?)\s*$', ini.read_text(encoding='utf-8-sig', errors='replace'), re.M)
        if found:
            places.append(program.parent / found[1])
    files = {file.resolve(): None for place in places if place.is_dir() for file in place.glob('*.uae') if file.is_file()}
    return [{'name': file.stem, 'path': str(file), 'about': about_configuration(file)}
            for file in sorted(files, key=lambda f: f.stem.lower())]


CHIPSETS = {'ocs': 'OCS Agnus + OCS Denise', 'ecs_agnus': 'ECS Agnus + OCS Denise', 'ecs_denise': 'OCS Agnus + ECS Denise',
            'ecs': 'Full ECS (Agnus + Denise)', 'aga': 'AGA'}


def about_configuration(file, extra=()):
    """What matters for testing, in the order and with the names of WinUAE: {'description', 'details': [[page, words]]}.

    extra: lines that change the configuration, as for the compiler.
    """
    try:
        text = file.read_text(encoding='mbcs', errors='replace')
    except OSError:
        return {'description': '', 'details': []}
    text = '\n'.join([text, *extra])
    values = dict(re.findall(r'^([\w.]+)=(.*?)\s*$', text, re.M))     # the last one counts, as in WinUAE
    number = lambda key, normal=0: int(values[key]) if values.get(key, '').isdigit() else normal
    yes = lambda key: values.get(key, '').lower() in ('true', 'yes')
    size = lambda kb: f'{kb // 1024} MB' if kb % 1024 == 0 else f'{kb} KB'
    if number('cachesize'):
        speed = 'as fast as possible, with JIT'
    elif values.get('cpu_speed', 'real') == 'real':
        speed = 'like a real Amiga' if yes('cycle_exact') or yes('cpu_cycle_exact') else 'about real speed'
    else:
        speed = 'as fast as possible' if values['cpu_speed'] == 'max' else 'its own speed setting'
    chipset = values.get('chipset', 'ocs').lower()
    rom = re.search(r'v\d+\.\d+(\.\d+)?', values.get('kickstart_rom_file_id', ''))
    memory = [('Chip', int((number('chipmem_size', 1) or 0.5) * 512)), ('Slow', number('bogomem_size') * 256),
              ('Fast (Z2)', number('fastmem_size') * 1024), ('Fast (Z3)', number('z3mem_size') * 1024),
              ('Fast (on the board)', (number('a3000mem_size') + number('mbresmem_size')) * 1024)]
    drives = sum(values.get(f'floppy{n}type', '0' if n < 2 else '-1') != '-1' for n in range(4))
    return {'description': values.get('config_description', ''), 'details': [
        ['CPU', f"{values.get('cpu_model') or values.get('cpu_type', '68000')}, {speed}"],
        ['Chipset', CHIPSETS.get(chipset, chipset) + (', NTSC' if yes('ntsc') else '')],
        ['ROM', f'Kickstart {rom[0][1:]}' if rom else 'not known'],
        ['RAM', ', '.join(f'{size(kb)} {kind}' for kind, kb in memory if kb)],
        ['Floppy drives', str(drives or 'none')]]}


def config(title, machine, drives, playing=False, silent=False, minimized=False):
    """The complete configuration. When a line is there twice, WinUAE uses the last one.

    For playing the window takes the mouse as soon as it is active. In a test the mouse stays free.
    Silent: no sound as long as the window is not the active one. A video still gets the sound.
    """
    mouse = f'win32.start_not_captured={"false" if playing else "true"}', *['win32.active_capture_automatically=true'] * playing
    window = [*['win32.inactive_nosound=true', 'win32.iconified_nosound=true'] * silent, *['win32.start_iconified=true'] * minimized]
    return '\n'.join([*machine, f'config_description={title}', 'use_gui=no', *mouse, *window,
                      'win32.inactive_pause=false', 'win32.iconified_pause=false', *drives]) + '\n'


# --- The settings file of WinUAE ---------------------------------------------------------

def video_settings(program):
    """Return the video codec that you chose in WinUAE, as {name: value}. Empty if there is none."""
    found, beside = {}, Path(program).with_name('winuae.ini')
    if beside.exists():
        text = beside.read_text(encoding='utf-8-sig', errors='replace')
        # Long values are spread over several lines. A path can also end in a backslash, so look at the next line.
        text = re.sub(r'\\[ \t]*\n[ \t]*(?=[0-9A-Fa-f]+[ \t]*\\?[ \t]*(\n|$))', '', text)
        section = ''
        for line in text.splitlines():
            if line.startswith('['):
                section = line.strip()
            elif section == '[AVConfiguration]' and '=' in line:
                name, value = line.split('=', 1)
                data = name.startswith(('Video', 'Audio')) and re.fullmatch(r'[0-9A-Fa-f ]+', value)
                digits = value.replace(' ', '')    # WinUAE 6.1 can write a long value half a byte short
                found[name.strip()] = bytes.fromhex(digits[:len(digits) // 2 * 2]) if data else value.strip()
        return found
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Arabuusimiehet\WinUAE\AVConfiguration') as key:
            for at in range(winreg.QueryInfoKey(key)[1]):
                name, value, _ = winreg.EnumValue(key, at)
                found[name] = value
    except OSError:
        pass
    return found


def ini(video):
    lines = ['[WinUAE]', 'Version=WinUAE 6.0.0', 'ROMCheckVersion=WinUAE 99.0.0', 'QuickStartMode=0',
             'Screenshot_Original=1', '',
             # Without a list of ROMs WinUAE looks for them first, and then waits for a click on OK.
             '[DetectedROMs]', 'ROM_087=:NOROM', '', '[AVConfiguration]']
    for name, value in video.items():
        if name == 'FileName':
            continue
        if isinstance(value, bytes):
            lines += [f'{name}={value.hex().upper()}'] if value else []
        else:
            lines.append(f'{name}={value}')
    return '\n'.join(lines) + '\n'


# --- The pipe ----------------------------------------------------------------------------

def kernel32():
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateFileW.restype = ctypes.c_void_p
    k.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                              ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    pointer = ctypes.POINTER(ctypes.c_uint32)
    k.SetNamedPipeHandleState.argtypes = [ctypes.c_void_p, pointer, ctypes.c_void_p, ctypes.c_void_p]
    k.GetNamedPipeServerProcessId.argtypes = [ctypes.c_void_p, pointer]
    for call in k.ReadFile, k.WriteFile:
        call.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, pointer, ctypes.c_void_p]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    return k


def pipe_exists():
    # Error 2 means that there is no such pipe. A pipe that is in use gives another error.
    return bool(kernel32().WaitNamedPipeW(PIPE, 1)) or ctypes.get_last_error() != 2


def locked():
    """Look if the PC is on the lock screen. Windows can go to standby there, and then WinUAE makes no pictures."""
    wts, info, size = ctypes.WinDLL('wtsapi32'), ctypes.POINTER(ctypes.c_int32)(), ctypes.c_uint32()
    wts.WTSQuerySessionInformationW.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
    wts.WTSFreeMemory.argtypes = [ctypes.c_void_p]
    if not wts.WTSQuerySessionInformationW(None, 0xffffffff, 25, ctypes.byref(info), ctypes.byref(size)):
        return False                               # not known
    try:
        return info[4] == 0                        # after Level, a gap, SessionId and SessionState: 0 is locked, 1 is not
    finally:
        wts.WTSFreeMemory(info)


def stay_awake():
    """Ask Windows to keep the PC and its screen on until this script ends. On the lock screen Windows ignores it.

    In standby WinUAE runs slowly or makes no pictures.
    """
    ctypes.WinDLL('kernel32').SetThreadExecutionState(ctypes.c_uint32(0x80000003))


def hold_pipe():
    """Keep the name of the pipe occupied, so that a WinUAE that starts now does not get it."""
    k = kernel32()
    k.CreateNamedPipeW.restype = ctypes.c_void_p
    k.CreateNamedPipeW.argtypes = [ctypes.c_wchar_p, *[ctypes.c_uint32] * 6, ctypes.c_void_p]
    pipe = k.CreateNamedPipeW(PIPE, 0x00080003, 0, 1, 512, 512, 0, None)     # the first and only one
    return None if pipe in (None, ctypes.c_void_p(-1).value) else pipe


def mark_in_use(path, wait=60):
    """Mark something as in use until this script ends. More scripts can do that at once: each locks one byte of a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    file, end = open(path, 'a'), time.time() + wait
    while time.time() < end:                       # "when_free" can have it for a moment
        for place in range(USERS):
            with contextlib.suppress(OSError):
                file.seek(place)
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
                return file
        time.sleep(0.1)
    raise WinuaeError(f'{path} stays in use')


@contextlib.contextmanager
def when_free(path):
    """Give True, and keep other scripts away from it, if no script has marked it as in use."""
    with open(path, 'a') as file:
        file.seek(0)
        try:
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, USERS)
        except OSError:
            yield False
            return
        try:
            yield True
        finally:
            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, USERS)


def send(pid, command, wait=10):
    """Send one command to the WinUAE with this process number and return the answer.

    WinUAE answers "404" to a key or other event, also when it worked.
    """
    answer = []

    def talk():
        k, end = kernel32(), time.time() + wait
        while True:
            pipe = k.CreateFileW(PIPE, 0xC0000000, 0, None, 3, 0, None)      # read and write, must exist
            if pipe not in (None, ctypes.c_void_p(-1).value):
                break
            if time.time() > end:
                return
            time.sleep(0.05)
        number, mode = ctypes.c_uint32(), ctypes.c_uint32(2)                 # 2: whole messages
        try:
            if k.GetNamedPipeServerProcessId(pipe, number) and number.value != pid:
                answer.append(WinuaeError('another WinUAE is running: close it first'))
                return
            k.SetNamedPipeHandleState(pipe, mode, None, None)
            data, reply = command.encode('ascii') + b'\0', ctypes.create_string_buffer(16384)
            if not k.WriteFile(pipe, data, len(data), number, None):
                return
            k.ReadFile(pipe, reply, len(reply) - 1, number, None)
            answer.append(reply.value.decode('latin-1'))
        finally:
            k.CloseHandle(pipe)

    thread = threading.Thread(target=talk, daemon=True)
    thread.start()
    thread.join(wait + 1)
    if not answer:
        raise WinuaeError(f'WinUAE does not answer to "{command}"')
    if isinstance(answer[0], Exception):
        raise answer[0]
    return answer[0]


def running(pid, program):
    """Look if this process is there and still is WinUAE: Windows uses old process numbers again."""
    k = kernel32()
    k.OpenProcess.restype = ctypes.c_void_p
    process = k.OpenProcess(0x00101000, False, pid)                          # to wait for it and ask its name
    if not process:
        return False
    k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    k.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p,
                                             ctypes.POINTER(ctypes.c_uint32)]
    alive = k.WaitForSingleObject(process, 0) == 0x102
    name, size = ctypes.create_unicode_buffer(1000), ctypes.c_uint32(1000)
    k.QueryFullProcessImageNameW(process, 0, name, size)
    k.CloseHandle(process)
    return alive and Path(name.value).name.lower() == Path(program).name.lower()


# --- One run -----------------------------------------------------------------------------

def activate(handle):
    """Make this window the active one. Return True if that worked."""
    # Windows often refuses this to a program in the background. So try, look if it worked, and try another way.
    user, mine = ctypes.WinDLL('user32'), ctypes.WinDLL('kernel32').GetCurrentThreadId()
    user.GetForegroundWindow.restype = wintypes.HWND
    for attempt in range(15):
        front = user.GetForegroundWindow()
        if front == handle:
            return True
        other = user.GetWindowThreadProcessId(wintypes.HWND(front), None)
        joined = attempt % 3 == 1 and other and user.AttachThreadInput(mine, other, True)
        if attempt % 3 == 2:                       # a key without a meaning: Windows then sees us as in use
            user.keybd_event(0xE8, 0, 0, 0)
            user.keybd_event(0xE8, 0, 2, 0)
        user.SetForegroundWindow(wintypes.HWND(handle))
        if joined:
            user.AttachThreadInput(mine, other, False)
        time.sleep(0.2)
    return False


class Machine:
    """A WinUAE that was started by these scripts. `folder` holds everything of this run.

    Only one WinUAE at a time can listen to the pipe, and that is the test machine. The machine for
    compiling and editing gets its work, also its keys, through the folder that is its drive Tool:.
    """

    def __init__(self, folder, pid, program, recording=False, listens=True):
        self.folder, self.pid, self.program = Path(folder), pid, str(program)
        self.recording, self.listens = recording, listens
        self.missed = 0                            # pictures that a locked PC did not give

    @classmethod
    def start(cls, program, folder, text, wait=30, listens=True):
        """Start WinUAE. With listens=False the caller first calls hold_pipe()."""
        if listens and pipe_exists():
            raise WinuaeError('a test machine is already open: close it first')
        folder = Path(folder)
        (folder / 'Videos').mkdir(parents=True, exist_ok=True)
        (folder / 'winuae.ini').write_text(ini(video_settings(program)), encoding='utf-8-sig')
        try:
            (folder / 'machine.uae').write_text(text, encoding='mbcs')
        except UnicodeEncodeError as e:
            raise WinuaeError(f'WinUAE cannot use this character in a path: {e.object[e.start]}')
        # Do not take the keyboard from the window that you are typing in.
        quiet = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=4)
        process = subprocess.Popen([str(program), '-ini', str(folder / 'winuae.ini'), '-datapath', str(folder),
                                    '-logfile', '-f', str(folder / 'machine.uae'), '-s', 'use_gui=no'],
                                   cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, creationflags=subprocess.DETACHED_PROCESS,
                                   startupinfo=quiet)
        machine, end = cls(folder, process.pid, program, listens=listens), time.time() + wait
        if not listens:
            return machine
        while not pipe_exists():
            if process.poll() is not None:
                raise WinuaeError(f'WinUAE stopped right away (code {process.returncode}). Look in {folder}')
            if time.time() > end:
                process.kill()
                raise WinuaeError(f'WinUAE did not open its pipe in {wait} seconds. Look in {folder}')
            time.sleep(0.2)
        send(machine.pid, 'CFG config_description', wait)
        return machine

    def to_front(self):
        """Make WinUAE the active window, so that a person can play at once and hears the sound."""
        user, wanted = ctypes.WinDLL('user32'), []
        user.GetForegroundWindow.restype = wintypes.HWND

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def look(window, _):
            pid = wintypes.DWORD()
            user.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(pid))
            if pid.value == self.pid and user.IsWindowVisible(wintypes.HWND(window)):
                wanted.append(window)
            return True

        for _ in range(20):
            user.EnumWindows(look, 0)
            if wanted:
                break
            time.sleep(0.2)
        if not wanted:
            return False
        return activate(wanted[0])

    def wake_sound(self):
        """Go to the taskbar and back, for a configuration without sound in the background.

        WinUAE starts in the background, and then stays silent until it becomes the active window once more.
        """
        time.sleep(2)                              # first WinUAE must have its sound ready
        user = ctypes.WinDLL('user32')
        user.FindWindowW.restype = wintypes.HWND
        away = activate(user.FindWindowW('Shell_TrayWnd', None))
        time.sleep(0.3)
        return self.to_front() and away

    def full_speed(self):
        """Windows 11 slows a program down when it is minimized: after 20 seconds WinUAE ran at 68%. Not in a test.

        This counts only for this WinUAE, until it closes. An older Windows refuses it, and that does no harm.
        """
        k = kernel32()
        k.OpenProcess.restype = ctypes.c_void_p
        k.SetProcessInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
        process = k.OpenProcess(0x0200, False, self.pid)                     # to change how it runs
        if process:
            # 4: power throttling. Then version 1, for the speed (1) and the timer (4), off (0).
            k.SetProcessInformation(process, 4, (ctypes.c_uint32 * 3)(1, 5, 0), 12)
            k.CloseHandle(process)

    def save(self, path):
        Path(path).write_text(json.dumps({'folder': str(self.folder), 'pid': self.pid, 'program': self.program,
                                          'recording': self.recording, 'listens': self.listens}), encoding='utf-8')

    @classmethod
    def load(cls, path):
        if not Path(path).exists():
            raise WinuaeError('no WinUAE was started with "start"')
        return cls(**json.loads(Path(path).read_text(encoding='utf-8')))

    def alive(self):
        return running(self.pid, self.program)

    def event(self, name, value=1):
        if self.listens:
            send(self.pid, f'EVT {name} {value}')
        else:
            self.job([f'Tool:uaecmd {name} {value}'])

    def job(self, commands, wait=30):
        """Let the Amiga run a script, and wait until it is done. Only without the pipe."""
        tool = self.folder / 'tool'
        with self.only_one(wait):
            (tool / 'done').unlink(missing_ok=True)
            script = '\n'.join(['FailAt 21', *commands, 'Echo >Tool:done $RC', 'CD Tool:', ''])
            (tool / 'job.new').write_bytes(script.encode('latin-1'))
            end = time.time() + 10
            while (tool / 'busy').exists():        # the Amiga may still have the last script open
                with contextlib.suppress(OSError):
                    (tool / 'busy').unlink()
                    break
                if time.time() > end:
                    raise WinuaeError('the last script on the Amiga did not end')
                time.sleep(0.05)
            (tool / 'job.new').replace(tool / 'job')   # the Amiga sees it only when it is complete
            self.wait_for(tool / 'done', wait)

    @contextlib.contextmanager
    def only_one(self, wait):
        """One script at a time: you can compile while another command looks at the editor."""
        with open(self.folder / 'job.lock', 'a') as file:
            end = time.time() + wait + 30
            while True:
                try:
                    file.seek(0)
                    msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.time() > end:
                        raise WinuaeError('the compile machine is busy with something else')
                    time.sleep(0.1)
            try:
                yield
            finally:
                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)

    def wait_for(self, file, seconds):
        """Wait until the Amiga has written this file."""
        end = time.time() + seconds
        while not (file.exists() and file.stat().st_size):
            if not self.alive():
                raise WinuaeError('WinUAE was closed before the work was done')
            if time.time() > end:
                raise WinuaeError(f'no answer from the Amiga in {seconds} seconds. Look in {self.folder}')
            time.sleep(0.1)
        time.sleep(0.2)

    def stop(self, wait=20):
        """Stop WinUAE and wait until it is gone, so that its files can be used again."""
        if self.alive():
            if self.recording:
                self.video(False)
            if self.listens:
                with contextlib.suppress(WinuaeError):
                    send(self.pid, 'IPC_QUIT')
            else:                                  # the same as a click on the close button
                subprocess.run(['taskkill', '/PID', str(self.pid)], capture_output=True)
            end = time.time() + (wait if self.listens else 5)
            while self.alive():
                if time.time() > end:
                    if not self.listens:           # nothing to save there: it only has copies
                        subprocess.run(['taskkill', '/F', '/PID', str(self.pid)], capture_output=True)
                        time.sleep(1)
                        return
                    subprocess.run(['taskkill', '/F', '/PID', str(self.pid)], capture_output=True)
                    time.sleep(1)
                    raise WinuaeError('WinUAE did not stop by itself and was ended')
                time.sleep(0.2)

    # Keys

    def press(self, *keys, seconds=KEY_TIME):
        if not self.listens:
            down, up = key_lines(*keys)
            if seconds <= KEY_TIME:
                self.job(down + up)
            else:
                self.job(down)
                time.sleep(seconds)
                self.job(up)
            return
        for key in keys:
            self.event(event_name(key), 1)
            time.sleep(0.04)
        time.sleep(seconds)
        for key in reversed(keys):
            self.event(event_name(key), 0)
        time.sleep(0.04)

    def type(self, text):
        if not self.listens:
            self.job(type_lines(text))
            return
        for c in text:
            self.press(*typed(c), seconds=0.06)

    # Pictures

    def screenshot(self, name, wait=10):
        shut = locked()
        before, end = set(self.folder.glob('*.png')), time.time() + (3 if shut else wait)
        self.event('SPC_SCREENSHOT')
        while True:
            new = [p for p in self.folder.glob('*.png') if p not in before and p.stat().st_size]
            with contextlib.suppress(PermissionError):     # Windows can still hold a new file for a moment
                if new and new[0].read_bytes()[-8:-4] == b'IEND':
                    return new[0].replace(self.folder / f'{name}.png')
            if time.time() > end:
                if shut:
                    raise NoPicture('no picture: the PC is locked')
                raise WinuaeError('WinUAE did not make a screenshot. It cannot do that when the PC is in standby or its screen went off by itself')
            time.sleep(0.1)

    def picture(self, name):
        """A screenshot during a test. On a locked PC the test goes on without it: the log files still say a lot."""
        try:
            self.screenshot(name)
        except NoPicture as e:
            self.missed += 1
            print(f'  ({name}: {e})', flush=True)

    def video(self, on):
        if on == self.recording:
            return
        if on and 'VideoConfigurationVars' not in (self.folder / 'winuae.ini').read_text(encoding='utf-8-sig'):
            raise WinuaeError('no video codec: choose one in WinUAE under Output, once, and enable video')
        self.event('SPC_VIDEORECORD')
        self.recording = on

    # Steps

    def do(self, step):
        """Carry out one step, such as "key F5" or "wait 10"."""
        word, rest = parse(step)
        if word == 'wait':
            end = time.time() + rest
            while time.time() < end:
                if not self.alive():
                    raise WinuaeError(f'WinUAE stopped during "{step}"')
                time.sleep(max(0, min(0.5, end - time.time())))
        elif word == 'key':
            self.press(*rest)
        elif word == 'hold':
            self.press(*rest[0], seconds=rest[1])
        elif word == 'type':
            self.type(rest)
        elif word == 'shot':
            self.picture(rest)
        elif word == 'video':
            self.video(rest)
        elif word == 'event':
            self.event(*rest)


def typed(c):
    """The keys for one character."""
    return ('SHIFT_LEFT', SHIFTED[c]) if c in SHIFTED else (PLAIN[c],)


def event_name(key):
    """What WinUAE calls it: the joystick and the mouse buttons have their own names."""
    return key if key in BUTTONS.values() else f'KEY_{key}'


def key_lines(*keys):
    """The Amiga commands to press keys, and those to release them."""
    return ([f'Tool:uaecmd {event_name(key)} 1' for key in keys],
            [f'Tool:uaecmd {event_name(key)} 0' for key in reversed(keys)])


def type_lines(text):
    return [line for c in text for part in key_lines(*typed(c)) for line in part]


# The names as people write them, to help with a mistake
NAMES = ['Esc', 'Tab', 'Ctrl', 'CapsLock', 'Shift', 'Alt', 'LAmiga', 'Amiga', 'Space', 'Up', 'Down', 'Left', 'Right', 'Help',
         'Del', 'Backspace', 'Return', 'Enter', *(f'F{n}' for n in range(1, 11)), 'JoyUp', 'JoyDown', 'JoyLeft', 'JoyRight',
         'JoyFire', 'JoyFire2', 'MouseLeft', 'MouseRight']
STEPS = {'wait': 'wait 10', 'key': 'key F5', 'hold': 'hold JoyRight 0.5', 'type': 'type hello', 'shot': 'shot title',
         'video': 'video start', 'event': 'event JOY1_LEFT 1'}
OTHER_WORDS = {'press': 'key', 'click': 'key', 'joystick': 'key', 'screenshot': 'shot', 'picture': 'shot', 'pause': 'wait',
               'sleep': 'wait', 'text': 'type', 'record': 'video'}


def key_codes(text):
    """Turn "F5", "Amiga+Shift+L" or "JoyRight+JoyFire" into the names of WinUAE."""
    codes = []
    for key in text.split('+'):
        code = KEY_NAMES.get(key.upper()) or BUTTONS.get(key.upper()) or PLAIN.get(key.lower())
        if not code:
            near = difflib.get_close_matches(key.lower(), [n.lower() for n in NAMES], 1)
            hint = next((f'. Did you mean {n}?' for n in NAMES if near and n.lower() == near[0]), '')
            raise WinuaeError(f'there is no key "{key}"{hint}' if key else 'which key? For example: key F5')
        codes.append(code)
    return codes


def seconds(text):
    value = float(text.strip().replace(',', '.'))
    if not 0 <= value < 100000:                    # also refuses "nan"
        raise ValueError
    return value


def parse(step):
    """Check one step and return its word and its value."""
    word, _, rest = step.strip().partition(' ')
    rest = rest.strip() if word != 'type' else rest
    with contextlib.suppress(ValueError):
        if word == 'wait':
            return word, seconds(rest)
        if word == 'key':
            return word, key_codes(rest)
        if word == 'hold':
            key, time_down = rest.split()
            return word, (key_codes(key), seconds(time_down))
        if word == 'type' and rest and all(c in PLAIN or c in SHIFTED for c in rest):
            return word, rest
        if word == 'shot' and re.fullmatch(r'[\w-]+', rest):
            return word, rest
        if word == 'video' and rest in ('start', 'stop'):
            return word, rest == 'start'
        if word == 'event':
            name, value = rest.split()
            return word, (name, int(value))
    why = {'wait': 'how many seconds?', 'key': 'which key?', 'hold': 'which key, and how many seconds?',
           'type': 'only letters and signs of an American keyboard', 'event': 'an event of WinUAE and a number',
           'video': 'only "video start" and "video stop"',
           'shot': 'a name for the picture, with only letters, digits, - and _'}
    if word in STEPS:
        example = 'shot ' + re.sub(r'[^\w-]+', '_', rest) if word == 'shot' and rest else STEPS[word]
        raise WinuaeError(f'"{step}": {why[word]} (for example: {example})')
    word = word.lower()
    near = OTHER_WORDS.get(word) or next(iter(difflib.get_close_matches(word, STEPS, 1)), None)
    raise WinuaeError(f'"{step}" is not a step. ' + (f'Did you mean: {near} {rest}' if near else f'The steps are: {", ".join(STEPS)}').strip())


def step_time(step):
    """About how many seconds a step takes."""
    word, value = parse(step)
    return {'wait': lambda: value, 'hold': lambda: value[1], 'key': lambda: KEY_TIME, 'type': lambda: 0.1 * len(value)}.get(word, lambda: 0)()
