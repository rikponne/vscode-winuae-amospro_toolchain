"""The control page: buttons, messages, results and settings in the browser.

It is only for this PC: it listens on 127.0.0.1, and its address has a secret part that is new each time.
The buttons start the same commands as the command line, each as its own program.
"""
import contextlib
import datetime
import html
import json
import mimetypes
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import tomllib
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import help_page
import projects
import results_page
import settings_text
import update
import winuae
import workbench
from settings_text import Wrong
from winuae import Machine, WinuaeError

RUN = re.compile(r'\d{4}-\d\d-\d\d_\d{6}_[\w-]+')
QUIET = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
PYTHON = str(Path(sys.executable).with_name(Path(sys.executable).name.replace('pythonw', 'python')))
# Commands of the page: the title, the box for its messages and what amiga.py gets.
# "edit" may stay open while others run, so it has a place of its own.
COMMANDS = {
    'build': ('Compile', 'compile', ['build']), 'disk': ('Make hard disk image', 'hand', ['disk']),
    'card': ('Make memory card image', 'hand', ['disk', '--card']),
    'lha': ('Make LHA archive', 'release', ['release', 'lha']), 'adf': ('Make floppy image', 'release', ['release', 'adf']),
    'whdload': ('Make WHDLoad archive', 'release', ['release', 'whdload']),
    'indent': ('Fix indentation', 'compile', ['indent']), 'edit': ('AMOS', 'compile', ['edit']),
    'close': ('Close the WinUAE of the compiler', 'compile', ['close']), 'play': ('Run', 'run', None),
    'stop': ('Stop', 'run', ['stop']), 'shot': ('Screenshot', 'run', None), 'video': ('Video', 'run', None),
    'test': ('Test', 'tests', None)}
USES_SOURCE = 'build', 'indent', 'edit', 'disk', 'card', 'lha', 'adf', 'whdload', 'play', 'test'
IDLE = 300                                         # without a page for 5 minutes, and nothing busy: stop


class Job:
    """One command that runs, with what it says."""

    def __init__(self, number, title, box, command, first=None, name=None):
        self.number, self.title, self.box, self.lines, self.code, self.stopped = number, title, box, [first] * bool(first), None, False
        self.name = name                           # of its button
        self.closing = False                       # broken off, but its machine is not closed yet
        self.start, self.end = time.time(), None
        self.process = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=QUIET,
                                        env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
        threading.Thread(target=self.follow, daemon=True).start()

    def follow(self):
        for line in self.process.stdout:
            self.lines.append(line.decode('utf-8', 'replace').rstrip())
            del self.lines[:-3000]
        code = self.process.wait()
        self.end = time.time()
        self.code = code

    def about(self):
        return {'number': self.number, 'name': self.name, 'title': self.title, 'box': self.box, 'lines': self.lines, 'code': None if self.closing else self.code,
                'stopped': self.stopped, 'seconds': round((self.end or time.time()) - self.start)}


class Control:
    """The page of one project. Another project has a page of its own."""

    def __init__(self, folder, check, read_settings):
        self.folder, self.check, self.read_settings = folder, check, read_settings
        self.files, self.jobs, self.number = [projects.PC, folder and projects.file_of(folder)], {}, 0
        self.lock, self.seen, self.collected, self.sizes = threading.RLock(), time.time(), None, {}
        self.stamp, self.working = update.stamp(), 0      # the files that this page runs, and its requests that are not done yet

    details_until, details_of, known = 0, None, {}

    def settings(self):
        return self.read_settings(self.folder)

    def command(self, *arguments):
        return [PYTHON, '-u', str(projects.HERE / 'amiga.py'), '--project', str(self.folder), *arguments]

    # What the page shows

    def state(self):
        self.seen = time.time()
        result = {'jobs': {place: job.about() for place, job in self.jobs.items()}, 'problem': None, 'playing': None, 'save': None,
                  'folder': self.folder and str(self.folder), 'project': self.folder and self.folder.name,
                  'projects': [{'folder': str(f), 'name': f.name} for f in projects.known()],
                  'version': update.VERSION, 'build': self.stamp, 'update': update.known()}
        try:
            settings = self.settings()
        except Exception as e:                     # the page then asks for the settings
            words = str(e)
            if self.folder and not all(file.exists() for file in self.files):
                words = ('There are no settings yet' if not projects.PC.exists() else 'This project has no settings yet') + '. Fill them in under Settings.'
            return {**result, 'problem': words, 'missing': [], 'tests': [], 'machines': [], 'machine': '', 'details': {}, 'runs': []}
        runs = self.runs(settings)
        last = {}
        for run in runs:
            last.setdefault(run['test'], run)
        if settings.running.exists():
            try:
                machine = Machine.load(settings.running)
                about = json.loads((machine.folder / 'test.json').read_text())
                if about['test'] == 'live':
                    alive = machine.alive()
                    result['playing'] = {'machine': about['machine'], 'video': machine.recording, 'alive': alive}
                    if not alive and not self.busy('main') and self.collected != machine.folder:
                        self.collected = machine.folder            # closed by hand: collect the results, once
                        self.start('stop', {})
            except (OSError, ValueError, KeyError, WinuaeError):
                pass
        return {**result, 'missing': settings.missing(), 'show_results': settings.test.get('show_results', True), 'source': settings.shown(settings.source),
                'save': {'source': str(settings.source), 'folders': [str(f) for f in (settings.drawer, settings.floppy_drawer, settings.extra_files) if f]},
                'machine': settings.run_machine(), 'compile_machine': settings.compile['machine'], 'compile_about': self.compiler_about(settings),
                'compiler_open': self.compiler_open(settings), 'machines': settings.profiles, 'details': self.details(settings),
                'compiled': settings.shown(settings.built.parent), 'images': settings.shown(settings.disk_images),
                'releases': settings.shown(settings.releases), 'runs': runs,
                'tests': [self.about_test(settings, name, test, last.get(name)) for name, test in settings.tests.items()]}

    def about_test(self, settings, name, test, last):
        machines, image = list(dict.fromkeys(map(settings.own, test.get('machines') or []))), None
        if test.get('floppy'):
            try:
                image = settings.floppy(name, must=False)
            except Exception:                      # the check of the settings says what is wrong
                pass
        return {'name': name, 'machine': ', '.join(machines), 'machines': machines, 'last': last, 'floppy': test.get('floppy'),
                'image': image and image.name, 'kind': 'floppy' if test.get('floppy') else test['start'] if test.get('start') in ('workbench', 'whdload') else 'quick'}

    def compiler_about(self, settings):
        """The details of the machine for compiling as it is really used, with the extra lines from settings.toml."""
        name = settings.compile['machine']
        file = name if name.lower().endswith('.uae') else next((c['path'] for c in settings.configurations() if c['name'].lower() == name.lower()), None)
        return winuae.about_configuration(Path(file), settings.compile.get('extra', [])) if file else None

    def compiler_open(self, settings):
        try:
            return Machine.load(settings.compiler_running).alive()
        except (OSError, ValueError, KeyError, WinuaeError):
            return False

    def details(self, settings):
        """The details of the hardware profiles, for the lists. Read again only now and then."""
        if time.time() > self.details_until or self.details_of != settings.winuae:
            self.known = {c['name']: c['about'] for c in winuae.configurations(settings.winuae)}
            self.details_until, self.details_of = time.time() + 5, settings.winuae
        return self.known

    def size(self, folder, open_now):
        """How large a folder with results is. It does not change any more after the run."""
        if open_now or folder.name not in self.sizes:
            size = sum(f.stat().st_size for f in folder.rglob('*') if f.is_file())
            if open_now or time.time() - folder.stat().st_mtime < 60:
                return size
            self.sizes[folder.name] = size
        return self.sizes[folder.name]

    def runs(self, settings):
        result = []
        if not settings.results.is_dir():
            return result
        in_use = self.in_use(settings)
        for folder in sorted(settings.results.iterdir(), reverse=True):
            if not RUN.fullmatch(folder.name) or not (folder / 'test.json').exists():
                continue
            try:
                about = json.loads((folder / 'test.json').read_text())
            except (OSError, ValueError):
                continue
            day = datetime.datetime.strptime(folder.name[:17], '%Y-%m-%d_%H%M%S')
            test = about.get('test', '')
            result.append({'folder': folder.name, 'test': test, 'name': results_page.NAMES.get(test, test),
                           'what': results_page.tested(about), 'size': self.size(folder, folder == in_use), 'machine': about.get('machine', ''),
                           'time': day.strftime('%d-%m-%Y %H:%M'), 'result': about.get('result'),
                           'message': about.get('message', ''), 'page': (folder / 'results.html').exists(),
                           'open': folder == in_use})
        return result

    def in_use(self, settings):
        """The folder of the test machine that is open now."""
        try:
            return Machine.load(settings.running).folder
        except (OSError, ValueError, WinuaeError):
            return None

    # The buttons

    def busy(self, place):
        return place in self.jobs and (self.jobs[place].code is None or self.jobs[place].closing)

    def updating(self):
        return self.busy('main') and self.jobs['main'].title == update.TITLE

    def start(self, name, more):
        settings = self.settings()
        if name not in COMMANDS:
            raise Wrong(f'unknown command "{name}"')
        title, box, choice = COMMANDS[name]
        place = 'edit' if name == 'edit' else 'main'
        machine = more.get('machine') or None
        if machine and machine not in settings.profiles:
            raise Wrong(f'"{machine}" is not ticked under Settings, Hardware profiles')
        if name == 'play':
            choice = ['start', '--front', *(['--machine', machine] if machine else []), *(['--record'] if more.get('record') else [])]
        elif name == 'test':
            test, times = more.get('test'), int(more.get('times') or 1)
            if test not in settings.tests:
                raise Wrong(f'there is no Test "{test}"')
            one = settings.tests[test]
            box = 'floppies' if one.get('floppy') else one['start'] if one.get('start') in ('workbench', 'whdload') else 'tests'
            title = f'Test {test}' + (f', {times} times' if times > 1 else '')
            choice = ['test', test, '--repeat', str(max(1, times)), *(['--machine', machine] if machine else [])]
        elif name == 'shot':
            choice = ['send', f'shot screenshot_{datetime.datetime.now():%H%M%S}']
        elif name == 'video':
            choice = ['send', 'video start' if more.get('on') else 'video stop']
        with self.lock:
            if self.updating():
                raise Wrong(f'"{update.TITLE}" is still busy')
            if self.busy(place):
                raise Wrong(f'"{self.jobs[place].title}" is still busy')
            self.number += 1
            self.jobs[place] = Job(self.number, title, box, self.command(*choice), self.saved(settings, name, more), name)
            return {'number': self.number}

    def update(self):
        """Get the newer version. This works without settings and without a project too."""
        with self.lock:
            for place in self.jobs:
                if self.busy(place):
                    raise Wrong(f'"{self.jobs[place].title}" is still busy')
            self.number += 1
            self.jobs['main'] = Job(self.number, update.TITLE, 'update', [PYTHON, '-u', str(projects.HERE / 'amiga.py'), 'update'])
            return {'number': self.number}

    @staticmethod
    def saved(settings, name, more):
        """Say which text a button uses. VS Code saved it first; in a browser it is what the editor saved last."""
        if name not in USES_SOURCE or name == 'test' and settings.tests[more['test']].get('floppy'):
            return None
        if more.get('saved') is not None:
            return f"Saved: {', '.join(map(str, more['saved']))}" if more['saved'] else None
        try:
            when = settings.source.stat().st_mtime
        except OSError:
            return None
        ago, day = int((time.time() - when) // 60), datetime.datetime.fromtimestamp(when)
        words = 'just now' if ago < 1 else f'{ago} minute{"s" * (ago > 1)} ago' if ago < 60 else f'{ago // 60} hour{"s" * (ago >= 120)} ago' if ago < 1440 else None
        return f'Source: {settings.source.name}, last saved at {day:%H:%M} ({words})' if words else f'Source: {settings.source.name}, last saved on {day:%d-%m-%Y at %H:%M}'

    def cancel(self, place):
        """Break off a command, and close the machine that it used."""
        job = self.jobs.get(place)
        if not job or job.code is not None or job.stopped:
            return
        if job.title == update.TITLE:
            raise Wrong('An update cannot be broken off: it could leave a mix of old and new files')
        job.stopped = job.closing = True
        try:
            self.break_off(place, job)
        finally:
            job.closing = False

    def break_off(self, place, job):
        if place == 'edit':                        # this closes AMOS too; the command then ends by itself
            subprocess.run(self.command('close'), capture_output=True, creationflags=QUIET)
            time.sleep(1)
        if job.code is None:
            job.process.kill()
            job.process.wait()
        settings = self.settings()
        if place == 'main':
            subprocess.run(self.command('close', '--unused'), capture_output=True, creationflags=QUIET)
        if place == 'main' and settings.running.exists():
            time.sleep(0.5)
            job.lines.append('Broken off. Closing WinUAE ...')
            subprocess.run(self.command('stop'), capture_output=True, creationflags=QUIET)

    def delete(self, names):
        settings = self.settings()
        for name in names:
            folder = settings.results / name
            if not RUN.fullmatch(name) or not (folder / 'test.json').exists():
                raise Wrong(f'{name} is not a folder with results')
            if folder == self.in_use(settings):
                raise Wrong(f'{name} is still in use')
            shutil.rmtree(folder)

    def show_file(self, name, line):
        """Open the source at a line in VS Code."""
        settings = self.settings()
        path = (settings.folder / name).resolve()
        if not path.is_relative_to(settings.folder) or not path.is_file():
            raise Wrong(f'{name} is not in the project')
        code = shutil.which('code')
        if not code:
            raise Wrong('VS Code was not found on this PC')
        subprocess.Popen([code, '--reuse-window', '--goto', f'{path}:{int(line)}'], creationflags=QUIET)

    def text(self, file):
        """The manual or the README (About). Links to other files of the toolchain go to GitHub."""
        text = (projects.HERE / file).read_text(encoding='utf-8')
        return re.sub(r'\]\((?!README\.md|MANUAL\.md)([\w-]+(?:\.md)?)\)', rf']({update.PAGE}/blob/main/\1)', text)

    def open_link(self, address):
        """Open a web page that the manual or About names. A tab of VS Code cannot do that itself."""
        if not address.startswith('https://') or f']({address})' not in self.text('MANUAL.md') + self.text('README.md'):
            raise Wrong('this link is not in the manual')
        webbrowser.open(address)

    def open_folder(self, name):
        settings = self.settings()
        if name in ('compiled', 'images', 'releases'):
            folder = {'compiled': settings.built.parent, 'images': settings.disk_images, 'releases': settings.releases}[name]
            if not folder.is_dir():
                raise Wrong(f'{folder} is not there yet')
            return os.startfile(folder)
        folder = settings.results / name
        if not RUN.fullmatch(name) or not folder.is_dir():
            raise Wrong(f'{name} is not a folder with results')
        os.startfile(folder)

    # The settings

    def settings_now(self):
        if not self.folder:
            raise Wrong('Choose the folder of your project first.')
        new = [not file.exists() for file in self.files]
        texts = [projects.HERE.joinpath('settings.example.toml').read_text(encoding='utf-8') if new[0] else self.read(self.files[0]),
                 self.first_settings() if new[1] else self.read(self.files[1])]
        pc = tomllib.loads(texts[0])
        return {'new': new, 'texts': texts, 'values': settings_text.sections(settings_text.together(pc, tomllib.loads(texts[1]))),
                'pages': settings_text.PAGES, 'about': settings_text.ABOUT, 'more': settings_text.MORE,
                'test': settings_text.ONE_TEST, 'floppy': settings_text.FLOPPY, 'workbench': settings_text.WORKBENCH,
                'workbench_help': settings_text.WORKBENCH_HELP, 'keys': winuae.NAMES,
                'folder': str(self.folder), 'partitions': self.partitions(pc.get('compile', {}).get('disk', '')),
                'configurations': self.configurations(pc.get('winuae', {}).get('program', ''))}

    @staticmethod
    def read(file):
        return file.read_bytes().decode('utf-8-sig')

    def first_settings(self):
        """The start for a new project: the example without its tests and names. The source is filled in when there is only one."""
        text = projects.HERE.joinpath('project_settings.example.toml').read_text(encoding='utf-8').partition('# Tests:')[0].rstrip() + '\n'
        old = settings_text.sections(tomllib.loads(text))
        found = [f for deep in ('', '*/', '*/*/') for f in self.folder.glob(deep + '*.asc')]
        source = str(found[0].relative_to(self.folder)) if len(found) == 1 else ''
        new = {**old, 'project': {**old['project'], 'source': source, 'drawer': '', 'program': ''}, 'logs': {'collect': [], 'errors': []}}
        return settings_text.changed_text(text, old, new)

    @staticmethod
    def partitions(disk):
        """The Amiga names in a disk file. Empty when it has no partition table."""
        try:
            path = projects.HERE / disk
            return workbench.partitions(path) if disk and path.is_file() else []
        except OSError:
            return []

    def configurations(self, program):
        try:
            return winuae.configurations(Path(projects.HERE, program)) if program else []
        except OSError:
            return []

    def look_at_steps(self, steps):
        """Check the steps while somebody types them. Return the remarks for each line and the time that they take."""
        remarks, total = [], 0
        for number, step in enumerate(steps, 1):
            if not str(step).strip():
                continue
            try:
                took = winuae.step_time(str(step).strip())
                total += took
                if took > 300:
                    remarks.append([number, 'look', f'"{step}" takes more than {int(took // 60)} minutes. Is that right?'])
            except WinuaeError as e:
                remarks.append([number, 'bad', str(e)])
        return {'remarks': remarks, 'seconds': round(total), 'steps': sum(bool(str(s).strip()) for s in steps)}

    def set_on_pc(self, section, key, make):
        """One setting of this PC that is saved at once, apart from the others. make gets the value of now."""
        with self.lock:
            text = self.read(projects.PC)
            old = settings_text.sections(tomllib.loads(text))
            value = make(old.get(section, {}).get(key))
            result = self.with_values(text, old, {**old, section: {**old.get(section, {}), key: value}})
            self.write(projects.PC, result)
        return {'before': text, 'text': result, 'value': value}

    def use_instead(self, name, own):
        """A test asks for a hardware profile that this PC does not have: use one of its own. The project stays as it is."""
        if own not in self.settings().profiles:
            raise Wrong(f'"{own}" is not ticked under Settings, Hardware profiles')
        return self.set_on_pc('winuae', 'instead', lambda now: [*(p for p in now or [] if p[0].lower() != name.lower()), [name, own]])

    @staticmethod
    def write(file, text):
        new = file.with_name(file.name + '.new')
        new.write_bytes(text.encode('utf-8'))
        new.replace(file)

    @staticmethod
    def with_values(text, old, new):
        """The text of a file with other values. It keeps its own line ends."""
        result = settings_text.changed_text(text.replace('\r\n', '\n'), old, new)
        return result.replace('\n', '\r\n') if '\r\n' in text else result

    def new_texts(self, sent):
        """Return (the new texts of both files, the changes in words)."""
        old = [settings_text.sections(tomllib.loads(text)) for text in sent['texts']]
        both = settings_text.together(*old)
        for section, values in sent['values'].items():     # inside the project: seen from its folder, for another PC
            for key in ('source', 'drawer', 'floppy_drawer', 'extra_files', 'output', 'disk_images') if section == 'project' else ('floppy', 'workbench_disk'):
                if values.get(key):
                    values[key] = self.short(values[key])
        new = settings_text.cleaned(both, sent['values'])
        texts = [self.with_values(*one) for one in zip(sent['texts'], old, settings_text.apart(new, old))]
        return texts, settings_text.differences(both, new)

    def short(self, name):
        path = Path(str(name).strip())
        inside = path.is_absolute() and path.is_relative_to(self.folder) and path != self.folder
        return str(path.relative_to(self.folder)) if inside else name

    def check_settings(self, sent):
        texts, changes = self.new_texts(sent)
        good, message = self.check(self.folder, texts)
        return {'good': good, 'message': message, 'changes': changes}

    def save_settings(self, sent):
        texts, changes = self.new_texts(sent)
        with self.lock:
            for file, new, text in zip(self.files, sent['new'], sent['texts']):
                if (self.read(file) if file.exists() else None) != (None if new else text):
                    raise Wrong(f'{file.name} was changed somewhere else in the meantime. Nothing was saved. Press "Undo all changes" to read it again.')
            projects.prepare(self.folder)
            for file, new, before, text in zip(self.files, sent['new'], sent['texts'], texts):
                if new or text != before:
                    self.write(file, text)
        projects.remember(self.folder)
        good, message = self.check(self.folder, texts)
        return {'good': good, 'message': message, 'changes': changes, 'saved': True}

    def open_project(self, folder):
        """Start the page of another project, and return its address. Without a folder: ask for one."""
        folder = folder or self.browse('folder', '', False)['path']
        if not folder:
            return {'address': None}
        folder = projects.choose(folder)
        if folder == self.folder:
            return {'address': None}
        subprocess.Popen([PYTHON, str(projects.HERE / 'amiga.py'), '--project', str(folder), 'page', '--no-browser'], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=QUIET)
        for _ in range(60):
            if address := open_page(folder):
                return {'address': address}
            time.sleep(0.25)
        raise Wrong(f'the control page of {folder} did not start')

    def browse(self, kind, value, project):
        """Ask for a file or a folder with the window of Windows. A page cannot know the full path itself."""
        base = self.folder if project else projects.HERE
        start = Path(base, value or '.').resolve()
        code = ('import sys,tkinter as t,ctypes\nfrom tkinter import filedialog as f\n'
                'ctypes.windll.shcore.SetProcessDpiAwareness(1)\nr=t.Tk();r.withdraw();r.attributes("-topmost",True)\n'
                'k,d=sys.argv[1:]\nsys.stdout.reconfigure(encoding="utf-8")\n'
                'print((f.askdirectory if k=="folder" else f.askopenfilename)(parent=r,initialdir=d))')
        place = start if kind == 'folder' else start.parent
        answer = subprocess.run([PYTHON, '-c', code, kind, str(place)], capture_output=True, creationflags=QUIET)
        path = answer.stdout.decode('utf-8', 'replace').strip()
        if not path:
            return {'path': None}
        return {'path': self.short(str(Path(path))) if project else str(Path(path))}


def handler(control, secret):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def handle(self):
            with contextlib.suppress(ConnectionError):     # the browser went away: that is normal
                super().handle()

        def log_message(self, *_):
            pass

        def answer(self, code, data, kind='application/json', more=()):
            if not isinstance(data, bytes):
                data = json.dumps(data).encode('utf-8')
            self.send_response(code)
            for name, value in (('Content-Type', kind), ('Content-Length', str(len(data))), ('Cache-Control', 'no-store'),
                                ('X-Content-Type-Options', 'nosniff'), ('Referrer-Policy', 'no-referrer'), *more):
                self.send_header(name, value)
            self.end_headers()
            if self.command != 'HEAD':
                self.wfile.write(data)

        def place(self):
            """The part of the address behind the secret, or None for somebody who does not know it."""
            host = self.headers.get('Host', '').rpartition(':')[0]
            parts = unquote(urlsplit(self.path).path).split('/', 2)
            if host not in ('127.0.0.1', 'localhost') or len(parts) < 3 or not secrets.compare_digest(
                    parts[1].encode(), secret.encode()):
                self.answer(404, {'error': 'not found'})
                return None
            return parts[2]

        def do_GET(self):
            place = self.place()
            if place is None:
                return
            if place == '':
                self.answer(200, Path(__file__).with_name('control_page.html').read_bytes(), 'text/html; charset=utf-8')
            elif place in ('help/manual', 'help/about'):
                text = control.text('MANUAL.md' if place == 'help/manual' else 'README.md')
                self.answer(200, help_page.to_html(text).encode(), 'text/html; charset=utf-8')
            elif place == 'state':
                self.answer(200, control.state())
            elif place == 'settings':
                try:
                    self.answer(200, control.settings_now())
                except Wrong as e:
                    self.answer(400, {'error': str(e)})
                except (tomllib.TOMLDecodeError, OSError) as e:
                    self.answer(400, {'error': f'The settings cannot be read: {e}. Correct this by hand first.'})
            elif place.startswith('results/'):
                self.file(place[8:])
            else:
                self.answer(404, {'error': 'not found'})

        do_HEAD = do_GET

        def file(self, name):
            """A file of the results. A video asks for parts, so that you can jump in it."""
            try:
                folder = control.settings().results
            except Exception:
                return self.answer(404, {'error': 'not found'})
            path = (folder / name).resolve()
            if RUN.fullmatch(name.rstrip('/')) and path.is_dir():
                files = sorted(f.relative_to(path).as_posix() for f in path.rglob('*') if f.is_file())
                items = ''.join(f'<li><a href="{quote(f)}">{html.escape(f)}</a></li>' for f in files)
                return self.answer(200, f'<!DOCTYPE html><meta charset="utf-8"><ul>{items}</ul>'.encode(), 'text/html')
            if not path.is_relative_to(folder) or not RUN.fullmatch(name.split('/')[0]) or not path.is_file():
                return self.answer(404, {'error': 'not found'})
            size, kind = path.stat().st_size, mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
            if path.suffix in ('.log', '.uae', '.ini', '.txt', '.json'):
                kind = 'text/plain; charset=latin-1'
            first, last, code, more = 0, size - 1, 200, [('Accept-Ranges', 'bytes')]
            part = re.fullmatch(r'bytes=(\d*)-(\d*)', self.headers.get('Range', ''))
            if part and (part[1] or part[2]) and size:
                first = int(part[1]) if part[1] else max(0, size - int(part[2]))
                last = min(last, int(part[2])) if part[1] and part[2] else last
                if first > last:
                    return self.answer(416, b'', kind, [('Content-Range', f'bytes */{size}')])
                last, code = min(last, first + (4 << 20) - 1), 206
                more.append(('Content-Range', f'bytes {first}-{last}/{size}'))
            with path.open('rb') as f:
                f.seek(first)
                self.answer(code, f.read(last - first + 1), kind, more)

        def do_POST(self):
            place = self.place()
            size = int(self.headers.get('Content-Length') or 0)
            data = self.rfile.read(size) if size < 1 << 20 else b''
            if place is None:
                return
            control.seen = time.time()
            with control.lock:
                control.working += 1
            try:
                sent = json.loads(data or b'{}')
                result = {
                    'start': lambda: control.start(sent['name'], sent),
                    'cancel': lambda: control.cancel(sent['place']),
                    'update': control.update,
                    'look': update.check,
                    'delete': lambda: control.delete(sent['names']),
                    'source': lambda: control.show_file(sent['file'], sent['line']),
                    'link': lambda: control.open_link(sent['address']),
                    'folder': lambda: control.open_folder(sent['name']),
                    'check': lambda: control.check_settings(sent),
                    'save': lambda: control.save_settings(sent),
                    'steps': lambda: control.look_at_steps(sent['steps']),
                    'instead': lambda: control.use_instead(sent['name'], sent['own']),
                    'project': lambda: control.open_project(sent.get('folder')),
                    'partitions': lambda: {'names': control.partitions(str(sent['disk']))},
                    'configurations': lambda: control.configurations(sent['program']),
                    'browse': lambda: control.browse(sent['kind'], sent.get('value'), bool(sent.get('project'))),
                }[place]()
                self.answer(200, result or {})
            except Exception as e:                 # the page shows it; the server must go on
                known = isinstance(e, (Wrong, OSError)) or type(e).__name__ in ('Problem', 'WinuaeError', 'NoProject', 'NoUpdate')
                self.answer(400, {'error': str(e) if known else f'{type(e).__name__}: {e}'})
            finally:
                with control.lock:
                    control.working -= 1

    return Handler


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False                    # on Windows, two servers could otherwise have the same address


def open_page(folder):
    """The address of the page of a project, or None if it is not open."""
    try:
        address = projects.note_of(folder).read_text()
        urllib.request.urlopen(address + 'state', timeout=3).close()
        return address
    except (OSError, ValueError):
        return None


def serve(folder, check, read_settings, browser=True):
    """Show the page of a project. When it is open already, only show it again."""
    if folder and projects.file_of(folder).exists():
        projects.remember(folder)
    old = os.environ.pop('AMOS_CONTROL_PAGE', None)      # the address of a page with older files, see hand_over
    if not old and (address := open_page(folder)):
        print(f'The control page is open already: {address}', flush=True)
        if browser:
            webbrowser.open(address)
        return
    note = projects.note_of(folder)
    note.parent.mkdir(parents=True, exist_ok=True)
    secret = urlsplit(old).path.strip('/') if old else secrets.token_urlsafe(16)
    control = Control(folder, check, read_settings)
    server = take_over(urlsplit(old).port, handler(control, secret)) if old else Server(('127.0.0.1', 0), handler(control, secret))
    address = f'http://127.0.0.1:{server.server_port}/{secret}/'
    note.write_text(address)
    print(f'Control page: {address}\nIt stops by itself some minutes after you close it.', flush=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if browser:
        webbrowser.open(address)
    renewed, before, refused = False, control.stamp, None
    try:
        while time.time() - control.seen < IDLE or any(control.busy(place) for place in control.jobs):
            time.sleep(2)
            now = update.stamp()
            if now and now == before and now not in (control.stamp, refused) and not control.working and not any(
                    control.busy(place) for place in control.jobs):
                if renewed := hand_over(folder, address, server):
                    return
                refused = now                      # these files do not work: go on with the old ones
            before = now
    finally:
        if not renewed:
            note.unlink(missing_ok=True)
            server.shutdown()


def hand_over(folder, address, server):
    """The files of the toolchain have changed: start the page again with the new ones, at the same address."""
    command = [PYTHON, '-u', str(projects.HERE / 'amiga.py'), *(['--project', str(folder)] if folder else []), 'page', '--no-browser']
    new = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=QUIET,
                           env={**os.environ, 'AMOS_CONTROL_PAGE': address})
    late = threading.Timer(30, new.kill)
    late.start()
    ready = new.stdout.readline().strip() == b'ready'
    late.cancel()
    if ready:
        server.shutdown()
        server.server_close()
    else:
        new.kill()
    return ready


def take_over(port, handle):
    """The other side of hand_over: say that this version works, and wait until the address is free."""
    print('ready', flush=True)
    sys.stdout = sys.stderr = open(os.devnull, 'w')
    for _ in range(200):
        try:
            return Server(('127.0.0.1', port), handle)
        except OSError:
            time.sleep(0.1)
    sys.exit(1)
