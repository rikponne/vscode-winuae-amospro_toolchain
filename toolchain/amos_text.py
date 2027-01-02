"""Turn an .AMOS program (the format of the AMOS editor) into plain text, and merge edits.

AMOS stores keywords as numbers ("tokens"). The names of the keywords are in the
AMOS library and in the extension libraries, so those files are needed to read a
program. The format was worked out by Stuart Caie in amostools (MIT licence):
https://github.com/kyz/amostools
"""
import difflib
import math
import re
import struct
from pathlib import Path

NAMES = (0x0006, 0x000C, 0x0012, 0x0018)          # variable, label, procedure, label after Goto
LABEL = 0x000C
REMARKS = (0x064A, 0x0652)
OPEN_BRACKET = 0x0074
EXTENSION = 0x004E
# Tokens with extra bytes behind them that are not part of the text.
SKIP = {0x023C: 2, 0x0250: 2, 0x0268: 2, 0x027E: 2, 0x02BE: 2, 0x02D0: 2, 0x0404: 2, 0x25A4: 2,
        0x0290: 4, 0x029E: 4, 0x0316: 4, 0x0376: 8, 0x2A40: 6, 0x2A4A: 6, 0x2A54: 6, 0x2A64: 6}


class Unreadable(Exception):
    pass


class Conflict(Exception):
    pass


def word(data, at):
    return struct.unpack_from('>H', data, at)[0]


def long(data, at):
    return struct.unpack_from('>I', data, at)[0]


def read_library(data, slot):
    """Return {(slot, token): (kind, name)} from an AMOS or extension library."""
    start = long(data, 32) + 32 + 18 + (4 if data[50:54] == b'AP20' else 0)
    if slot:
        return read_names(data, slot, start, start + 6)
    # The AMOS library has a second list, for the operators. It begins with Xor, token -194.
    operators = data.index(b' xor\xa0O00\xff') - 4
    return {**read_names(data, 0, start, start), **read_names(data, 0, operators + 194, operators)}


def read_names(data, slot, start, at):
    tokens, last = {}, None
    while word(data, at):
        token = at - start
        at += 4
        end = at
        while data[end] < 0x80:
            end += 1
        name = data[at:end] + bytes([data[end] & 0x7F])
        at = end + 1
        kind = chr(data[at])
        while data[at] < 0xFD:
            at += 1
        at += 1
        at += (at - start) & 1
        if name == b'\0':                          # same name as the last one marked with '!'
            if last is None:
                continue
            name = last
        elif name.startswith(b'!'):
            name = last = name[1:]
        text = ' '.join(w[:1].upper() + w[1:] for w in name.decode('latin-1').split(' '))
        if text.endswith(' '):
            text, kind = text[:-1], 'I'
        tokens[slot, token & 0xFFFF] = kind, text
    return tokens


def extension_names(config):
    """Return {slot: file name} from AMOSPro_Interpreter_Config."""
    if config[:4] not in (b'PId1', b'PIdt'):
        raise Unreadable('not an AMOS Professional interpreter configuration')
    at = long(config, 4) + 16
    names = []
    while at + 2 <= len(config) and len(names) < 41:
        length = config[at + 1]
        names.append(config[at + 2:at + 2 + length].split(b'\0')[0].decode('latin-1'))
        at += length + 2
    # The first 15 names are system files, then come the extensions 1 to 26.
    return {slot: n.replace(':', '/').split('/')[-1] for slot, n in enumerate(names[15:], 1) if n}


def load_tokens(folder):
    """Read all token names from a folder with the libraries and the interpreter configuration."""
    files = {f.name.lower(): f for f in Path(folder).iterdir()}
    if 'amospro.lib' not in files or 'amospro_interpreter_config' not in files:
        raise Unreadable('AMOSPro.Lib or AMOSPro_Interpreter_Config is not on the AMOS disk')
    names = extension_names(files['amospro_interpreter_config'].read_bytes())
    tokens = read_library(files['amospro.lib'].read_bytes(), 0)
    for slot, name in names.items():
        if name.lower() in files:
            tokens.update(read_library(files[name.lower()].read_bytes(), slot))
    return tokens


def number(value):
    text = f'{value:G}'
    return text if '.' in text or 'E' in text else text + '.0'


def line_text(line, tokens):
    out = ' ' * (line[1] - 1)
    at, space, first, label_last = 2, False, True, False
    while at + 2 <= len(line):
        token = word(line, at)
        if token == 0:
            break
        at += 2
        label_last = False
        if token in NAMES:
            length, flags = line[at + 2], line[at + 3]
            name = line[at + 4:at + 4 + length].split(b'\0')[0].decode('latin-1').upper()
            out += (' ' if space else '') + name
            space = False
            if token == LABEL:
                out += '' if name[:1].isdigit() else ':'
                space = label_last = True
            elif flags & 1:
                out += '#'
            elif flags & 2:
                out += '$'
            at += 4 + length + (length & 1)
        elif token < EXTENSION or token == 0x2B6A:
            out += ' ' if space else ''
            space = False
            value = long(line, at)
            if token in (0x0026, 0x002E):
                length = word(line, at)
                quote = '"' if token == 0x0026 else "'"
                out += quote + line[at + 2:at + 2 + length].decode('latin-1') + quote
                at += 2 + length + (length & 1)
            elif token == 0x001E:
                out += f'%{value:b}'
                at += 4
            elif token == 0x0036:
                out += f'${value:X}'
                at += 4
            elif token == 0x003E:
                out += str(value - (1 << 32) if value >> 31 else value)
                at += 4
            elif token == 0x0046:
                power = value & 0x7F
                out += number(math.ldexp(value >> 8, power - 88) if power else 0)
                at += 4
            elif token == 0x2B6A:
                out += repr(struct.unpack_from('>d', line, at)[0])
                at += 8
            else:
                raise Unreadable(f'unknown constant {token:04X}')
        else:
            slot = 0
            if token == EXTENSION:
                slot, token = line[at], word(line, at + 2)
                at += 4
            if (slot, token) not in tokens:
                raise Unreadable(f'unknown keyword {token:04X} of extension {slot}: is its library in APSystem?')
            kind, name = tokens[slot, token]
            if kind not in 'O012V' and not first:
                space = True
            if space and not (slot == 0 and token == OPEN_BRACKET) and not name.startswith(' '):
                out += ' '
            out += name
            space = kind == 'I'
            if slot == 0 and token in REMARKS:
                length = line[at + 1]
                out += line[at + 2:at + 2 + length].split(b'\0')[0].decode('latin-1')
                at += 2 + length + (length & 1)
                space = False
            elif slot == 0:
                if token == 0x0376 and line[at + 6] & 0x30:
                    raise Unreadable('the program has a locked or compiled procedure')
                at += SKIP.get(token, 0)
        first = False
    return out


def to_lines(program, tokens):
    """Return the text of an .AMOS program as a list of lines."""
    if not program.startswith(b'AMOS'):
        raise Unreadable('not an .AMOS program')
    at, end, lines = 20, 20 + long(program, 16), []
    while at < end:
        size = program[at] * 2
        if size == 0:
            raise Unreadable('damaged .AMOS program')
        lines.append(line_text(program[at:at + size], tokens).rstrip())
        at += size
    return lines


def without_spaces(line):
    """The same line without the spaces that AMOS chooses itself. Those in front, in texts and in comments stay.

    A test in AMOS (F2) can store the same keyword in another way, and then it has another space next to it.
    """
    text = line.lstrip(' ')
    parts = re.split(r"""("[^"]*"?|'.*|\bRem\b.*)""", text)
    return line[:len(line) - len(text)] + ''.join(p if at % 2 else p.replace(' ', '') for at, p in enumerate(parts))


def merge(sent, before, after, now):
    """Put the edits made in AMOS into the source text.

    sent    the source lines as they were sent to AMOS
    before  the same program as AMOS shows it (one line for each line of `sent`)
    after   the program as AMOS saved it
    now     the source lines as they are in VS Code at this moment

    Only lines that were changed in AMOS are replaced, so spaces and capitals of all
    other lines stay as they are. Raises Conflict when the same place changed on both sides.
    """
    if len(sent) != len(before):
        raise Unreadable(f'AMOS has {len(before)} lines, the source has {len(sent)}')
    # Where the lines that were sent are now, after changes in VS Code.
    here = [c for c in difflib.SequenceMatcher(None, sent, now, False).get_opcodes() if c[0] != 'equal']
    result, shift = list(now), 0
    edits = [c for c in difflib.SequenceMatcher(None, [*map(without_spaces, before)], [*map(without_spaces, after)], False).get_opcodes() if c[0] != 'equal']
    for _, a1, a2, b1, b2 in edits:
        moved = 0
        for _, s1, s2, n1, n2 in here:
            if now[n1:n2] == after[b1:b2] and (s1, s2) == (a1, a2):
                break                              # already the same in VS Code
            if s1 <= a2 and a1 <= s2:
                raise Conflict(f'line {a1 + 1} was changed in AMOS and in VS Code')
            if s2 < a1:
                moved += (n2 - n1) - (s2 - s1)
        else:
            at = a1 + moved + shift
            result[at:at + a2 - a1] = after[b1:b2]
            shift += (b2 - b1) - (a2 - a1)
            continue
    return result
