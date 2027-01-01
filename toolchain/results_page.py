"""Make the report of a Run or a Test, results.html: the result, the screenshots and the log files. It opens in every browser."""
import html
import json
from urllib.parse import quote

STYLE = '''
:root { --size: 14px; color-scheme: light dark; --line: #8884; --good: light-dark(#1a7f37, #5fd17a); --bad: light-dark(#c62828, #ff8a80);
  --look: light-dark(#9a6200, #ffc266) }
body { font: var(--size)/1.5 "Segoe UI", sans-serif; margin: 0 auto; max-width: 1500px; padding: 14px }
h1 { margin: 0; font-size: 1.4em } h1.good { color: var(--good) } h1.bad { color: var(--bad) } h1.look { color: var(--look) }
h2 { margin: 20px 0 6px; font-size: 1.1em } p { margin: 4px 0 }
.shots { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(420px, 100%), 1fr)); gap: 16px }
video { display: block; width: min(800px, 100%); margin: 8px 0 }
figure { margin: 0 } figure img { width: 100%; display: block; border: 1px solid var(--line) }
pre { border: 1px solid var(--line); border-left-width: 4px; padding: 6px 8px; overflow: auto; max-height: 400px; margin: 4px 0 12px }
pre.bad { border-left-color: var(--bad) }
.wide { overflow-x: auto; margin: 14px 0 } table { border-collapse: collapse; width: 100% }
th, td { text-align: left; vertical-align: top; padding: 5px 12px 5px 0; border-bottom: 1px solid var(--line) } td img { width: 240px; display: block }
td.good { color: var(--good) } td.bad { color: var(--bad) } td.look { color: var(--look) }
'''

# The control page inside VS Code asks for light or dark
THEME = '''<script>const theme = new URLSearchParams(location.search).get('theme')
if (['light', 'dark'].includes(theme)) { const style = document.documentElement.style
  style.colorScheme = theme; style.setProperty('--size', '13px')   // the size of VS Code's own text
  addEventListener('DOMContentLoaded', () => { for (const a of document.querySelectorAll('a[href$="results.html"]')) a.href += location.search }) }</script>'''


NAMES = {'live': 'Run', 'edit': 'AMOS Editor'}


def tested(about):
    """What was tested, in words."""
    program = about.get('program', '')
    if about.get('test') == 'edit':
        return 'your source in the AMOS editor'
    if about.get('workbench'):
        return 'compiled program, ' + 'as its WHDLoad version, ' * about.get('whdload', False) + ('opened from Workbench as with a double-click' if about['workbench'] == 'script' else
                                       'started by the drawer WBStartup, because a script cannot control this Workbench. That is not quite a double-click')
    return f'floppy {program}' if program.lower().endswith('.adf') else 'compiled program' if program else 'on several hardware profiles'


def is_text(data):
    """A file with control codes or with many special letters is data, not a log."""
    return (all(c >= 32 or c in b'\t\n\r\f\x1b' for c in data)
            and sum(c > 126 for c in data) * 5 <= len(data))


def write(run, parts):
    page = run / 'results.html'
    page.write_text(f'<!DOCTYPE html>\n<html lang="en"><meta charset="utf-8"><meta name="viewport" '
                    f'content="width=device-width"><title>{html.escape(run.name)}</title><style>{STYLE}</style>\n{THEME}\n'
                    + '\n'.join(parts) + '\n</html>\n', encoding='utf-8')
    return page


def make_table(folder, name, worst, results):
    """Write the page of a test on several machines. It shows the pages of the runs, and gives those a way back."""
    head = {'good': 'Finished, no errors found', 'look': 'Finished, but look at this', 'failed': 'Failed'}
    word = {'good': 'Good', 'look': 'Look', 'failed': 'Failed'}
    kind = {'good': 'good', 'look': 'look', 'failed': 'bad'}
    rows = []
    for one in results:
        run, page, shot = one['folder'], '', ''
        if run:
            page = f'../{quote(run.name)}/results.html'
            if (run / 'Screenshots' / 'last_screen.png').exists():
                shot = f'<a href="{page}"><img loading="lazy" src="../{quote(run.name)}/Screenshots/last_screen.png" alt="Last screen"></a>'
            page = f'<a href="{page}">Open</a>'
            text = (run / 'results.html').read_text(encoding='utf-8')
            back = f'{THEME}\n<p><a href="../{quote(folder.name)}/results.html">Back to all hardware profiles</a></p>'
            (run / 'results.html').write_text(text.replace(THEME, back, 1), encoding='utf-8')
        rows.append(f'<tr><td>{html.escape(one["machine"])}</td><td class="{kind[one["result"]]}">{word[one["result"]]}</td>'
                    f'<td>{html.escape(one["message"])}</td><td>{shot}</td><td>{page}</td></tr>')
    return write(folder, [
        f'<h1 class="{kind[worst]}">{head[worst]}</h1>', f'<p>Test {html.escape(name)} on several hardware profiles</p>',
        '<div class="wide"><table><tr><th>Hardware profile</th><th>Result</th><th>Message</th><th>Last screen</th><th>Report</th></tr>',
        *rows, '</table></div>', '<p>A program that hangs is not noticed. So look at the last screens too.</p>'])


def make(run, steps, problem, errors, collected, others, note, remark=None):
    """Write the page of one run. errors, collected and others are names of files in the folder "files"."""
    def link(name, words=None):
        return f'<a href="{quote(name)}">{html.escape(words or name)}</a>'

    def log(name, kind=''):
        data = (run / 'files' / name).read_bytes()
        title = f'<p>{link(f"files/{name}", name)}, {len(data)} bytes</p>'
        if not is_text(data):
            return title
        text = data[-20000:].decode('latin-1').replace('\r', '')
        return f'{title}<pre class="{kind}">{html.escape(text)}</pre>'

    about = json.loads((run / 'test.json').read_text())
    if problem or errors:
        head, words = '<h1 class="bad">Failed</h1>', problem or f'The program wrote {", ".join(errors)}'
        words += f'. {remark}' if remark else ''
    elif remark:
        head, words = '<h1 class="look">Finished, but look at this</h1>', remark
    else:
        head, words = '<h1 class="good">Finished, no errors found</h1>', note
    shots = sorted((run / 'Screenshots').glob('*.png'), key=lambda f: f.stat().st_mtime)
    # After a good Run the last screen is only a link: somebody was there and saw it. A test can hang without anybody noticing.
    last = next((f for f in shots if f.name == 'last_screen.png'), None) if about['test'] == 'live' and not (problem or errors or remark) else None
    shots = [f for f in shots if f != last]
    videos = sorted((run / 'Videos').glob('*'))
    films = [f for f in videos if f.suffix == '.mp4']
    parts = [head, f'<p>{html.escape(words)}</p>',
             f'<p>{NAMES.get(about["test"]) or "Test " + html.escape(about["test"])} on {html.escape(about["machine"])}. '
             f'Tested: {html.escape(tested(about))}. {link("./", "Open the folder")}'
             + (f' · {link("Screenshots/last_screen.png", "Last screen")}' if last else '') + '</p>']
    if errors:
        parts += ['<h2>Errors</h2>', *(log(name, 'bad') for name in errors)]
    if shots:
        parts += ['<h2>Screenshots</h2><div class="shots">',
                  *(f'<figure><a href="Screenshots/{quote(f.name)}"><img loading="lazy" src="Screenshots/{quote(f.name)}" alt="{html.escape(f.stem)}"></a>'
                    f'<figcaption>{html.escape(f.stem)}</figcaption></figure>' for f in shots), '</div>']
    if videos:
        parts += ['<h2>Videos</h2>',
                  *(f'<video controls preload="auto" src="Videos/{quote(f.name)}"></video>' for f in films), *(f'<p>{link(f"Videos/{f.name}", f.name)}</p>' for f in videos)]
    if collected:
        parts += ['<h2>Log files</h2>', *(log(name) for name in collected)]
    if others:
        parts += ['<p>Your program also wrote: ' + ', '.join(link(f'files/{name}', name) for name in others)
                  + ' (not in your list under Settings, Log files)</p>']
    if steps:
        parts += ['<h2>Steps</h2>', f'<pre>{html.escape(chr(10).join(steps))}</pre>']
    return write(run, parts)
