"""Turn MANUAL.md and README.md into HTML for the tab Help of the control page. It knows only the Markdown that they use."""
import html
import re

LINK = re.compile(r'\[([^\]]+)\]\(([^)\s]+)\)')
ITEM = re.compile(r'(- |\d+\. )(.*)')
CELLS = re.compile(r'(?<!\\)\|')


def name_of(heading):
    """The name that GitHub gives a heading, for links to it."""
    return re.sub(r'[^\w\- ]', '', heading.lower()).replace(' ', '-')


def words(text):
    """Code, bold text and links in one line."""
    parts = re.split(r'(`[^`]+`)', text)
    for n, part in enumerate(parts):
        if n % 2:
            parts[n] = f'<code>{html.escape(part[1:-1])}</code>'
        else:
            parts[n] = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', html.escape(part))
    # A link can have code in its text, so the links come last.
    return LINK.sub(r'<a href="\2">\1</a>', ''.join(parts)).replace('**', '')


def to_html(text):
    """All blocks: headings, lists, tables, code and paragraphs."""
    lines, out, n = text.splitlines(), [], 0
    while n < len(lines):
        line = lines[n]
        n += 1
        if not line.strip():
            continue
        if line.startswith('```'):
            end = next((k for k in range(n, len(lines)) if lines[k].startswith('```')), len(lines))
            out.append(f'<pre>{html.escape(chr(10).join(lines[n:end]))}</pre>')
            n = end + 1
        elif line.startswith('#'):
            marks, heading = line.split(' ', 1)
            level = len(marks)
            out.append(f'<h{level} id="help-{name_of(heading)}">{words(heading)}</h{level}>')
        elif line.startswith('|'):
            rows = [line]
            while n < len(lines) and lines[n].startswith('|'):
                rows.append(lines[n])
                n += 1
            cells = [[words(cell.strip()) for cell in CELLS.split(row.strip())[1:-1]] for row in rows if not re.fullmatch(r'[|\s:-]+', row)]
            out.append('<div class="scroll"><table>' + ''.join(
                '<tr>' + ''.join(f'<{kind}>{cell}</{kind}>' for cell in row) + '</tr>'
                for kind, row in zip(['th'] + ['td'] * len(cells), cells)) + '</table></div>')
        elif item := ITEM.match(line):
            kind, items = 'ul' if item[1] == '- ' else 'ol', []
            n -= 1
            while n < len(lines) and (item := ITEM.match(lines[n])) and (item[1] == '- ') == (kind == 'ul'):
                inside, n = [item[2]], n + 1
                while n < len(lines) and (lines[n].startswith('  ') or not lines[n].strip() and lines[n + 1:n + 2] and lines[n + 1].startswith('  ')):
                    inside.append(re.sub(r'^ {1,%d}' % len(item[1]), '', lines[n]))
                    n += 1
                body = to_html('\n'.join(inside))
                items.append(f'<li>{re.sub("^<p>(.*?)</p>", r"\1", body, count=1)}</li>')
                if n < len(lines) and not lines[n].strip() and lines[n + 1:n + 2] and ITEM.match(lines[n + 1]):
                    n += 1
            out.append(f'<{kind}>{"".join(items)}</{kind}>')
        else:
            while n < len(lines) and lines[n].strip() and not re.match(r'[#|]|```|- |\d+\. ', lines[n]):
                line += ' ' + lines[n]
                n += 1
            out.append(f'<p>{words(line)}</p>')
    return '\n'.join(out)
