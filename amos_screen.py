"""Read the text on the AMOS screen from a screenshot.

AMOS Professional writes with the standard font of the Amiga. Its letters come from your own Kickstart ROM.
"""
import re
import zlib
from pathlib import Path


class Unreadable(Exception):
    pass


def picture(path):
    """Read a screenshot. Return its width and its lines, each with 3 bytes (red, green, blue) for a pixel."""
    data, at, packed = Path(path).read_bytes(), 8, b''
    while at < len(data):
        size, kind = int.from_bytes(data[at:at + 4], 'big'), data[at + 4:at + 8]
        part = data[at + 8:at + 8 + size]
        if kind == b'IHDR':
            width, height, form = int.from_bytes(part[:4], 'big'), int.from_bytes(part[4:8], 'big'), part[8:13]
        elif kind == b'IDAT':
            packed += part
        at += size + 12
    if form not in (b'\x08\x02\0\0\0', b'\x08\x06\0\0\0'):
        raise Unreadable(f'{path} is a kind of picture that the scripts do not know')
    step = 3 if form[1] == 2 else 4
    raw, length, before, lines = zlib.decompress(packed), width * step, bytes(width * step), []
    for y in range(height):
        start = y * (length + 1)
        how, line = raw[start], bytearray(raw[start + 1:start + 1 + length])
        for x in range(length) if how else ():
            left, up = line[x - step] if x >= step else 0, before[x]
            if how == 4:
                corner = before[x - step] if x >= step else 0
                a, b, c = abs(up - corner), abs(left - corner), abs(left + up - 2 * corner)
                add = left if a <= b and a <= c else up if b <= c else corner
            else:
                add = (0, left, up, (left + up) // 2)[how]
            line[x] = (line[x] + add) & 255
        lines.append(bytes(line) if step == 3 else bytes(v for i, v in enumerate(line) if i % 4 != 3))
        before = line
    return width, lines


def letters(rom):
    """Find the font in a Kickstart ROM (2.0 or newer). Return {8 bytes: letter}."""
    data, big_a = Path(rom).read_bytes(), bytes.fromhex('3c66667e66666600')
    at = data.find(big_a[0])                       # one row of all letters, then the next row: 192 bytes each
    while at >= 0:
        if data[at:at + 8 * 192:192] == big_a:
            return {data[at + n - 65:at + n - 65 + 8 * 192:192]: chr(n) for n in range(32, 127)}
        at = data.find(big_a[0], at + 1)
    raise Unreadable(f'{rom} does not have the font that is needed to read the AMOS screen')


COLOURS = {'white': lambda r, g, b: r > 200 and g > 200 and b > 200,
           'yellow': lambda r, g, b: r > 200 and g > 200 and b < 120,
           'red': lambda r, g, b: r > 200 and g < 60 and b < 60}


def read(path, font, hidden=False):
    """Return the text on the screen as a list of (colour, text), from top to bottom.

    With hidden=True a message can be partly under the mouse pointer: a ? stands for what cannot be read.
    """
    width, lines = picture(path)
    step, lines, found = 6 if width > 1000 else 3, lines[::2], []
    for colour, fits in COLOURS.items():
        known, rows = {}, []
        for line in lines:
            bits = 0
            for x in range(0, len(line) - step + 1, step):
                pixel = line[x:x + 3]
                if pixel not in known:
                    known[pixel] = fits(*pixel)
                bits = bits << 1 | known[pixel]
            rows.append(bits)
        cells = len(lines[0]) // step // 8 + 1
        shifted = [[(bits << shift).to_bytes(cells + 2, 'big') for bits in rows] for shift in range(8)]
        y = 0
        while y + 8 <= len(rows):
            best = ''
            if any(rows[y:y + 8]):
                for form in shifted:
                    text = ''.join(font.get(bytes(cell), '\0') for cell in zip(*form[y:y + 8]))
                    # Other things on the same line give unknown signs: keep the longest readable part.
                    parts = re.split(' {3,}', text.replace('\0', '?')) if hidden else text.split('\0')
                    part = max(parts, key=lambda p: len(re.sub('[ ?]', '', p))).strip()
                    if len(re.sub('[ ?]', '', part)) > len(re.sub('[ ?]', '', best)):
                        best = part
            if len(re.sub(r'[^A-Za-z0-9]', '', best)) >= 3:
                found.append((y, colour, best))
                y += 8
            else:
                y += 1
    return [(colour, text) for _, colour, text in sorted(found)]


def has(screen, text):
    return any(text in line for _, line in screen)


def header(screen):
    """Return the line number and the program name in the header of the editor, or None."""
    for colour, text in screen:
        match = re.search(r'\bL-(\d+)\s.*Edit-(.+)$', text) if colour == 'yellow' else None
        if match:
            return int(match[1]), match[2].strip()
    return None


def run_error(path, font, screen):
    """Return (line number, message) from the box that AMOS shows when a program stops with an error."""
    if not has(screen, 'Editor [RETURN]') and not has(screen, 'Direct mode [ESC]'):
        return None
    box = [text for colour, text in read(path, font, hidden=True) if colour == 'yellow']
    for text in box:
        match = re.match(r'(.+) at line (\d+)\.$', text)
        if match:
            return int(match[2]), match[1]
    return 1, f'AMOS shows an error, but its line is hidden (by the mouse pointer?): {box[0] if box else ""}'


def same(text, message):
    """Compare what was read with a message of AMOS. A ? fits every letter, but most must be readable."""
    return (len(text) == len(message) and all(a in ('?', b) for a, b in zip(text, message))
            and text.count('?') * 2 < len(text))


def red_line(path):
    """Look if AMOS shows a message in the header of the editor: a line that is mostly red."""
    width, lines = picture(path)
    red = b'\xff\0\0'
    return any(sum(line[x:x + 3] == red for x in range(0, len(line), 3)) > width * 0.4
               for line in lines[:len(lines) // 4])
