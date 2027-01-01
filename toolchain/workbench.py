"""Start a program from Workbench, and the small scripts and files for that. It knows nothing about the settings.

A Workbench Test starts from a copy of a Workbench disk. One line in its S:User-Startup starts S:Test-Start in the
background. That waits until Workbench is there and then opens the program. The program is on a second disk, "Test:".
"""
import re
import struct

# The command CD for Kickstart 1.3, which does not have it in its Shell. Source: cd.s.
CD = bytes.fromhex(
    '000003f3000000000000000100000000000000000000001c000003e90000001c48e73002423008ff0c100022661252882248'
    '1019670a0c00002266f64229ffff24082c78000443fa003c70004eaefdd876144a8067262c40220274fe4eaeffac2200670e'
    '76004eaeff82220067044eaeffa6224e2c7800044eaefe6220034cdf400c4e75646f732e6c69627261727900000003f2')

START_UP = 'CD {drawer}\n{program}\n'              # the start-up script of a disk with only the program
LOG = 'Test-Start.log'                             # on the disk with the program: how starting it went
OWN = 'Test-Start.log', 'Test-Start.rexx', 'Test-Copy', 'Test-Icon'
LINE = 'Run >NIL: Execute S:Test-Start'

# From Workbench 3.5 a script can work Workbench itself: open a drawer and open an icon, as a double-click does.
TEST_START = '''FailAt 21
If EXISTS SYS:System/RexxMast
SYS:System/RexxMast >NIL:
EndIf
SYS:Rexxc/RX >NIL: Test:Test-Start.rexx
'''
REXX = '''/* Open the program with Workbench itself, as a double-click does. */
options results
options failat 21
do 300 while ~show('P', 'WORKBENCH')
   address command 'C:Wait 1'
end
if ~show('P', 'WORKBENCH') then exit
address workbench
call try 'WINDOW "Test:" OPEN'
call try 'WINDOW "Test:{drawer}" OPEN'
call try 'ICON WINDOW "Test:{drawer}" NAMES "{program}" SELECT'
/* This is written before the program starts: after a disk write Workbench draws its windows again. */
call note 'ready'
address command 'C:Wait 4'
'ICON WINDOW "Test:{drawer}" NAMES "{program}" OPEN'
if rc ~= 0 then call note 'Workbench could not open the icon ('WORKBENCH.LASTERROR')'
exit

try:
   parse arg what
   do 60
      what
      if rc = 0 then return
      address command 'C:Wait 1'
   end
   call note 'Workbench could not do this: 'what' ('WORKBENCH.LASTERROR')'
   exit

note:
   if open('log', 'Test:Test-Start.log', 'W') then do
      call writeln 'log', arg(1)
      call close 'log'
   end
   return
'''
# An older Workbench has only the drawer WBStartup: it opens everything there when it starts.
OLD_LINE = 'Execute S:Test-Start'
OLD_TEST_START = 'Execute Test:Test-Copy\n'
COPY = '''FailAt 21
C:Copy "Test:{drawer}" SYS:WBStartup ALL QUIET
{delete}C:Copy Test:Test-Icon "SYS:WBStartup/{program}.info" QUIET
Echo >Test:Test-Start.log "ready"
'''


def quoted(name):
    return name if re.fullmatch(r'[\w.-]+', name) else f'"{name}"'


def with_line(user_startup, by_script):
    """S:User-Startup with one more line at the end. It keeps everything that is there."""
    line = LINE if by_script else OLD_LINE
    return user_startup.rstrip(b'\n') + b'\n' * bool(user_startup.strip()) + line.encode() + b'\n'


def can_be_worked(library):
    """Look in workbench.library if a script can work this Workbench."""
    return b'LASTERROR' in library and b'UNZOOMWINDOW' in library


def version_of(library):
    """The main version of a library of the Amiga, such as 40 for Workbench 3.1. None if it is not known."""
    found = re.search(rb'version[ .\w]*? (\d\d)\.\d', library)
    return int(found[1]) if found else None


def kickstart_version(rom):
    """The main version of a Kickstart ROM, such as 34 for 1.3. None if it is not known."""
    major = struct.unpack('>H', rom[12:14])[0] if len(rom) > 14 else 0
    return major if 30 <= major <= 60 else None


NAMES = {33: '1.2', 34: '1.3', 36: '2.0', 37: '2.04', 38: '2.1', 39: '3.0', 40: '3.1', 44: '3.5', 45: '3.9', 46: '3.1.4', 47: '3.2'}


def shown(version):
    return NAMES.get(version, f'version {version}')


def partitions(path):
    """The names in the partition table (RDB) of a disk file, the one that starts the Amiga first. Empty without a table."""
    found = []
    with open(path, 'rb') as f:
        blocks = [f.read(512) for _ in range(16)]
        table = next((b for b in blocks if b[:4] == b'RDSK'), None)
        if not table:
            return []
        at = struct.unpack('>I', table[28:32])[0]
        while at != 0xffffffff and len(found) < 50:
            f.seek(at * 512)
            block = f.read(512)
            if block[:4] != b'PART':
                break
            at, flags = struct.unpack('>2I', block[16:24])
            name = block[37:37 + min(31, block[36])].decode('latin-1')
            starts, priority = flags & 1, struct.unpack('>i', block[188:192])[0]
            found.append((not starts, -priority, len(found), name))
    return [name for *_, name in sorted(found)]


# The icons for a program or a drawer without one. A dot is see-through, # and o are colour 1 and 2: white and black
# on Workbench 1.3, black and white later. + is colour 3, orange or blue. So both look right on every Workbench.
MONITOR = """
..############################################..
##oooooooooooooooooooooooooooooooooooooooooooo##
##oooooooooooooooooooooooooooooooooooooooooooo##
##oooo####################################oooo##
##oooo##++++++++++++++++++++++++++++++++##oooo##
##oooo##++++++++++oo++++++++++++++++++++##oooo##
##oooo##++++++++++oooooo++++++++++++++++##oooo##
##oooo##++++++++++oooooooooo++++++++++++##oooo##
##oooo##++++++++++oooooooooooo++++++++++##oooo##
##oooo##++++++++++oooooooooo++++++++++++##oooo##
##oooo##++++++++++oooooo++++++++++++++++##oooo##
##oooo##++++++++++oo++++++++++++++++++++##oooo##
##oooo##++++++++++++++++++++++++++++++++##oooo##
##oooo####################################oooo##
##oooooooooooooooooooooooooooooooooooooooooooo##
##oooooooooooooooooooooooooooooooooo++++oooooo##
..############################################..
..............##oooooooooooooooo##..............
........################################........
"""
DRAWER = """
################################################
##oooooooooooooooooooooooooooooooooooooooooooo##
##oo########################################oo##
##oo##++++++++++++++++++++++++++++++++++++##oo##
##oo##++++++++++++++++++++++++++++++++++++##oo##
##oo##++++++++++++################++++++++##oo##
##oo##++++++++++++##oooooooooooo##++++++++##oo##
##oo##++++++++++++################++++++++##oo##
##oo##++++++++++++++++++++++++++++++++++++##oo##
##oo##++++++++++++++++++++++++++++++++++++##oo##
##oo########################################oo##
##oooooooooooooooooooooooooooooooooooooooooooo##
################################################
"""


def standard_icon(drawing, drawer=False):
    """An icon from one of the drawings above, for a program or for a drawer."""
    rows = drawing.split()
    wide, high, anywhere = len(rows[0]), len(rows), 0x80000000
    planes = b''.join(int(''.join(str('.#o+'.index(dot) >> plane & 1) for dot in row), 2).to_bytes(wide // 8, 'big')
                      for plane in (0, 1) for row in rows)
    # struct DiskObject: type 2 is a drawer and 3 a tool, which gets 4 KB of stack
    icon = struct.pack('>HHI4H3H4IIHIBBIIIIIII', 0xE310, 1, 0, 0, 0, wide, high + 1, 4, 3, 1, 1, 0, 0, 0, 0, 0, 0,
                       2 if drawer else 3, 0, 0, 0, anywhere, anywhere, int(drawer), 0, 0 if drawer else 4096)
    if drawer:                                     # its window
        icon += struct.pack('>4HBB7I4HHII', 20, 20, 400, 100, 255, 255, 0, 0x240027F, 0, 0, 0, 0, 0, 90, 40, 65535, 65535, 1, 0, 0)
    return icon + struct.pack('>5HIBBI', 0, 0, wide, high, 2, 1, 3, 0, 0) + planes


def with_tool_type(icon, word):
    """An icon with one more tool type. Icons of Workbench 2.0 and later keep what comes behind them."""
    number = lambda at: struct.unpack('>I', icon[at:at + 4])[0]
    at = 78 + 56 * bool(number(66))                # behind the drawer
    for picture in 22, 26:
        if number(picture):
            wide, high, deep = struct.unpack('>3H', icon[at + 4:at + 10])
            at += 20 + ((wide + 15) // 16 * 2 * high * deep if number(at + 10) else 0)
    if number(50):
        at += 4 + number(at)                       # the default tool
    new = word.encode('latin-1') + b'\0'
    new = struct.pack('>I', len(new)) + new
    if not number(54):
        return icon[:54] + struct.pack('>I', 1) + icon[58:at] + struct.pack('>I', 8) + new + icon[at:]
    end = at + 4
    for _ in range(number(at) // 4 - 1):
        end += 4 + number(end)
    return icon[:at] + struct.pack('>I', number(at) + 4) + icon[at + 4:end] + new + icon[end:]


def files_for(drawer, program, by_script, icon=b'', others=()):
    """The files on the disk "Test:" that start the program. others: icons that must not be opened too."""
    if by_script:
        texts = {'Test-Start.rexx': REXX.replace('{drawer}', drawer).replace('{program}', program)}
        return {name: text.encode('latin-1') for name, text in texts.items()}
    delete = ''.join(f'C:Delete "SYS:WBStartup/{name}" QUIET\n' for name in others)
    return {'Test-Copy': COPY.format(drawer=drawer, program=program, delete=delete).encode('latin-1'),
            'Test-Icon': with_tool_type(icon, 'DONOTWAIT')}
