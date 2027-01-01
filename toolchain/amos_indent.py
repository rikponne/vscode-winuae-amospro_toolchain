"""Indent an AMOS program like the AMOS editor does with Indent (F3), without starting AMOS.

Only the spaces at the start of the lines change. Words, capitals and empty lines stay as they are.
"""
import re

OPEN = re.compile(r'(For|Repeat|While|Do|If|Procedure)\b', re.I)
CLOSE = re.compile(r'(Next|Until|Wend|Loop|End ?If|End ?Proc)\b', re.I)
ELSE = re.compile(r'Else\b', re.I)
REMARK = re.compile(r"\s*('|Rem\b)", re.I)
LABEL = re.compile(r'\s*(?!(?:Repeat|Do|Else|Next|Wend|Loop|Return)\b)\w+:\s*$', re.I)
# A text between quotes. A text between ' ' can only come behind one of these signs; elsewhere ' is a remark.
TEXT = re.compile(r'"[^"]*(?:"|$)|(?<=[=(,;+])\s*\'[^\']*\'')


class Unbalanced(Exception):
    pass


def commands(line):
    """Return the commands in a line, without texts, remarks and a label in front."""
    if REMARK.match(line):
        return []
    parts = []
    for part in TEXT.sub('""', line).split(':'):
        if REMARK.match(part):
            break
        parts.append(' '.join(part.split()))
    return parts


def levels(line):
    """Return how many levels a line goes back itself, and how many levels the next line is deeper or higher."""
    depth = lowest = 0
    for part in commands(line):
        if CLOSE.match(part):
            depth -= 1
            lowest = min(lowest, depth)
        elif ELSE.match(part):
            lowest = min(lowest, depth - 1)
        elif OPEN.match(part) and not re.search(r'\bThen\b', part, re.I):
            depth += 1
    return -lowest, depth


def indent(lines, spaces=3, subroutines=True):
    """Return the lines with new spaces in front.

    With subroutines, labels go to the left and the lines between a label and its Return go one
    level deeper. AMOS itself does not do that. Raises Unbalanced when the blocks are not complete.
    """
    depths, depth, opened = [], 0, []
    for number, line in enumerate(lines, 1):
        back, change = levels(line)
        if depth < back:
            raise Unbalanced(number, f'"{line.strip()}" ends a block that was not started')
        if re.match(r'\s*(Procedure|End ?Proc)\b', line, re.I) and depth != back:
            raise Unbalanced(opened[-1], f'this block is not ended before line {number}')
        depths.append(depth - back)
        depth += change
        del opened[max(0, depths[-1]):]
        opened += [number] * (depth - len(opened))
    if depth:
        raise Unbalanced(opened[-1], 'this block is not ended')
    if subroutines:
        start, last = None, ''
        for at, line in enumerate(lines):
            if LABEL.match(line):
                # The code before a label can run on into it. Then both belong to the same subroutine.
                if depths[at] == 0 and (start is None or re.match(r'Goto\b|(End|Edit|Direct)$', last, re.I)):
                    start = at
                depths[at] = 0
            elif re.match(r'\s*Procedure\b', line, re.I):
                start = None
            elif start is not None and depths[at] == 0 and [c.lower() for c in commands(line)] == ['return']:
                for i in range(start + 1, at):
                    depths[i] += not LABEL.match(lines[i])
                start = None
            if depths[at] == 0 and commands(line) and not LABEL.match(line):
                last = commands(line)[-1]
    return [' ' * (spaces * depth) + line.lstrip(' \t') if line.strip() else line
            for depth, line in zip(depths, lines)]
