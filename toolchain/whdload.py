"""Make the drawer of a WHDLoad version of a program: the wrapper (slave), its icon, and the drawer "data".

WHDLoad puts Workbench aside, starts Kickstart 3.1 and gives the program an Amiga of its own. The wrapper is
whdload.slave, made from whdload.s. WHDLoad itself and the Kickstart files are not here: a user has those already.
"""
import re
import struct
from pathlib import Path

SLAVE = Path(__file__).resolve().parent.parent / 'amiga_programs' / 'whdload.slave'
DATA = 'data'                                      # the drawer that the program sees as its disk
# WHDCtrl is inside the wrapper: it goes back to Workbench when the program has ended.
START_UP = '{program}\nWHDCtrl Quit\n'
STARTED = 'Test-Started'                           # only in a Test: written when the wrapper has started
TOOL_TYPES = 'PRELOAD', 'SPLASHDELAY=0', 'NONETWORK'      # without PRELOAD the music stops while a file is loaded
STACK = 10240
KB = 1024
# Kickstart 3.1. The first one also works on a 68000 and 68010; the others need a 68020 or better.
KICKSTARTS = 'kick40063.A600', 'kick40068.A1200', 'kick40068.A4000'
# On the copy of the Workbench disk for Tests: the files must be on the disk with the program, not in the user's drawer for saves.
NOT_IN_TESTS = 'savepath', 'savedir'


class Wrong(Exception):
    """Something the user can correct."""


def names(drawer, program):
    """The names of the drawer and of the wrapper. An icon adds .info, and a name has at most 30 letters."""
    return f'{drawer[:17]}_WHDLoad', f'{program[:19]}.slave'


def slave(name, about='', chip_kb=1024, other_kb=1024):
    """The wrapper for one program. WHDLoad names the drawer with the saved files after it, so each needs its own name."""
    if not re.fullmatch(r'[^/:"*?#%|~()\[\]\'\x00-\x1f]+', name):
        raise Wrong(f'"{name}" cannot be the name of the WHDLoad version: it is also the name of the drawer with saved files. '
                    'Use letters, digits, spaces and simple signs')
    for value, least, most, what in (chip_kb, 512, 2044, 'Chip RAM'), (other_kb, 256, 8192, 'other RAM'):
        if type(value) is not int or not least <= value <= most or value % 4:
            raise Wrong(f'WHDLoad, {what}: use a number of KB from {least} to {most} that can be divided by 4, not {value!r}')
    code = SLAVE.read_bytes()
    chip, other = chip_kb * KB, other_kb * KB
    sizes = f'Kickstart 3.1, {chip_kb} KB Chip and {other_kb} KB other RAM'
    # The marks that whdload.s has in these places
    for mark, new in ((0x123000, chip), (0x145000 + 512 * KB, other + 512 * KB), (0x145000, other)):
        code = put(code, struct.pack('>I', mark), struct.pack('>I', new))
    for letter, size, text in (b'N', 32, name), (b'C', 64, about or 'Made with AMOS Professional'), (b'I', 64, sizes):
        try:
            data = text.encode('latin-1')
        except UnicodeEncodeError:
            raise Wrong(f'"{text}" has signs that the Amiga does not know')
        if len(data) > size:
            raise Wrong(f'"{text}" is too long for the WHDLoad version: use at most {size} letters')
        code = put(code, letter * size + b'\0', data.ljust(size + 1, b'\0'))
    return code


def put(code, mark, new):
    if code.count(mark) != 1:
        raise Wrong(f'{SLAVE} is damaged: get the toolchain from GitHub again')
    return code.replace(mark, new)


def project_icon(icon, slave_name):
    """The icon of the program as an icon that opens the wrapper with WHDLoad."""
    number = lambda at: struct.unpack('>I', icon[at:at + 4])[0]
    text = lambda words: struct.pack('>I', len(words) + 1) + words.encode('latin-1') + b'\0'
    if len(icon) < 78 or icon[:2] != b'\xe3\x10':
        raise Wrong('the icon of your program is not an icon of the Amiga')
    at = pictures = 78 + 56 * bool(number(66))     # behind the drawer
    for picture in 22, 26:
        if number(picture):
            wide, high, deep = struct.unpack('>3H', icon[at + 4:at + 10])
            at += 20 + ((wide + 15) // 16 * 2 * high * deep if number(at + 10) else 0)
    end = at
    if number(50):
        end += 4 + number(end)                     # the old default tool
    if number(54):
        count = number(end) // 4 - 1               # the old tool types
        end += 4
        for _ in range(count):
            end += 4 + number(end)
    types = f'SLAVE={slave_name}', *TOOL_TYPES
    # 4 is a project: an icon that opens another program. No drawer, and the stack that WHDLoad gets.
    head = icon[:48] + b'\x04' + icon[49:50] + struct.pack('>II', 1, 1) + icon[58:66] + bytes(8) + struct.pack('>I', STACK)
    return (head + icon[pictures:at] + text('WHDLoad') + struct.pack('>I', 4 * (len(types) + 1))
            + b''.join(map(text, types)) + icon[end:])


def prefs(old):
    """S:WHDLoad.prefs for the copy of a Workbench disk that Tests use."""
    lines = [line for line in old.decode('latin-1').splitlines()
             if re.split(r'[=\s;/]', line.strip().lower())[0] not in NOT_IN_TESTS]
    return '\n'.join([*lines, '']).encode('latin-1')
