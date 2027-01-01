"""Read what the Amiga itself says on the screen: its text window, a requester or a crash (Guru Meditation).

The letters come from your own Kickstart ROM. A program with its own font cannot be read this way.
"""
import re
import struct
from collections import Counter
from pathlib import Path

from amos_screen import picture

# The number of a guru, and what the first half says. (8000 000x: the processor stopped the program.)
GURU = r'(?:Error: *|Guru Meditation *#?)([0-9A-F]{4}) ?([0-9A-F]{4})'
GURUS = {'00000002': 'bus error: memory that is not there', '00000003': 'address error: a word at an odd address',
         '00000004': 'an instruction that the processor does not know', '00000005': 'division by zero',
         '00000006': 'a number outside its limits (CHK)', '00000007': 'overflow (TRAPV)',
         '00000008': 'an instruction that only the system may use', '0000000A': 'an instruction that the processor does not know',
         '0000000B': 'an instruction that the processor does not know, often of a maths chip',
         '01000005': 'the list of free memory is damaged', '01000009': 'memory was given back twice'}
# What it means when one of these is on the screen at the end of a test.
WRONG = [(r'Software error|[Tt]ask held|Program failed', 'the program crashed'),
         (r'Guru Meditation|Software Failure|left mouse button to continue|' + GURU, 'the Amiga crashed'),
         (r'failed return ?code', 'the program stopped with an error'),
         (r'(insert|replace) volume|Not a DOS disk|No disk|[Rr]ead/[Ww]rite error|is full|write.protected',
          'the Amiga asks something and waits for a click')]
# These lines say nothing about the error.
USUAL = (r'(System [Rr]equest|Software Failure|Press left mouse|Suspend .*Reboot|Retry .*Cancel|.*Commodore|.*All [Rr]ights [Rr]eserved|Release \d|\w*DOS$|'
         r'AMIGA ROM Operating|.*Hyperion|Developed under)')
PROMPT = r'\d+(\.[\w :./-]*)?>'


def fonts(rom):
    """Find the two standard fonts in a Kickstart ROM. Return a list of (width, height, {rows of a letter: letter})."""
    data, found = Path(rom).read_bytes(), []
    base = 0x1000000 - len(data)
    for at in range(20, len(data) - 32, 2):
        first, last, place, modulo, where = struct.unpack_from('>BBIHI', data, at)
        if (first, last) != (32, 255) or not base <= place < 0x1000000 or not base <= where < 0x1000000:
            continue
        height, _, width = struct.unpack_from('>HHH', data, at - 12)
        if (width, height) not in ((8, 8), (10, 9)) or modulo > 400:
            continue
        known = {}
        for number in range(95):                   # the letters lie next to each other in one long picture
            left, wide = struct.unpack_from('>HH', data, where - base + 4 * number)
            rows = []
            for y in range(height):
                start = place - base + y * modulo + left // 8
                bits = int.from_bytes(data[start:start + 4], 'big') >> (32 - left % 8 - wide)
                rows.append((bits & ((1 << wide) - 1)) << (width - wide) if wide <= width else 0)
            known.setdefault(tuple(rows), chr(32 + number))
        found.append((width, height, known))
    return found


def read(path, known):
    """Return the lines of text on the screen, from top to bottom."""
    width, lines = picture(path)
    step, lines = 6 if width > 1000 else 3, lines[::2]
    lines = [[line[x:x + 3] for x in range(0, len(line) - step + 1, step)] for line in lines]
    colours = [c for c, n in Counter(p for line in lines for p in line).most_common(9) if n > 20]
    found = {}
    for ink in colours if len(colours) > 1 else ():
        rows = [int(''.join('1' if p == ink else '0' for p in line), 2) for line in lines]
        size = len(lines[0])
        for wide, high, font in known:
            mask, y = (1 << wide) - 1, 0
            while y + high <= len(rows):
                band, best = rows[y:y + high], ''
                if band[0] | band[1] | band[2] and any(band[3:]):
                    for shift in range(wide):
                        cells = zip(*([row >> at & mask for at in range(size - wide - shift, -1, -wide)] for row in band))
                        text = ''.join(font.get(cell, '\0') for cell in cells)
                        part = max(text.split('\0'), key=lambda t: len(t.replace(' ', ''))).strip()
                        if len(part.replace(' ', '')) > len(best.replace(' ', '')):
                            best = part
                if len(re.sub(r'[^A-Za-z0-9>]', '', best)) >= 4 or re.fullmatch(PROMPT, best):
                    if len(best) > len(found.get(y, '')):
                        found[y] = best
                    y += high
                else:
                    y += 1
    return [found[y] for y in sorted(found)]


def judge(lines):
    """Return (what is wrong, what is remarkable) about the last screen of a test. Both can be None."""
    for sign, meaning in WRONG:
        if any(re.search(sign, line) for line in lines):
            said = [' '.join(line.split()) for line in lines if not re.match(f'{USUAL}|{PROMPT}', line)]
            guru = next(filter(None, (re.search(GURU, line) for line in lines)), None)
            if guru:                               # the first digit 8 only says that the Amiga cannot go on
                number = f'{int(guru[1] + guru[2], 16) & 0x7fffffff:08X}'
                meaning += f' ({GURUS[number]})' if number in GURUS else ''
            return f'{meaning}: {" / ".join(said)}', None
    if any(re.match(PROMPT, line) for line in lines):
        return None, 'The program ended before the test was over.'
    return None, None


def is_empty(path):
    """Look if the whole picture has one colour."""
    lines = picture(path)[1]
    return all(line == lines[0] for line in lines) and lines[0] == lines[0][:3] * (len(lines[0]) // 3)
