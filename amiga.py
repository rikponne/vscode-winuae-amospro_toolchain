#!/usr/bin/env python3
"""Compile, test and edit an AMOS program in WinUAE, from VS Code, the command line or by an AI assistant.

  amiga.py page                     open the control page in your browser: everything below, and the settings
  amiga.py check                    look if everything that is needed is there
  amiga.py build [--install]        compile the source; --install also puts the program in the project
  amiga.py disk                     compile if needed and save a hard disk image
  amiga.py disk --card              the same as an image for a memory card (CF or SD), for a real Amiga
  amiga.py release lha|adf|whdload  compile if needed and make an LHA archive, a floppy image or an LHA for WHDLoad, to share or publish
  amiga.py test NAME [--as-is]      compile if needed, make a temporary hard disk image, start it, do the steps of the test
  amiga.py test NAME --repeat 100   the same many times; stops at the first error, or use --keep-going
  amiga.py start [--as-is]          the same, but leave WinUAE open for "send"
  amiga.py send "STEP" ["STEP"...]  do steps in the WinUAE of "start"
  amiga.py stop                     stop that WinUAE and collect the files
  amiga.py close                    close the compile machine, which stays open between builds
  amiga.py vscode                   add the menu entries to VS Code
  amiga.py extension [--install]    make the extension for VS Code; --install also puts it in VS Code
  amiga.py edit [--run] [--steps "STEP"...]
                                    open the program in the AMOS editor; what you save there comes back
  amiga.py edit --validate          open it in the editor and let AMOS test it there (F2)
  amiga.py indent                   put the right spaces in front of every line of the source, without WinUAE
  amiga.py update                   get the newest version of the toolchain from GitHub, if there is one

--machine NAME (test and start) uses another hardware profile: the name of a configuration in WinUAE.
--record (start) records a video until "stop".
--front (start) makes WinUAE the active window, to control the program yourself.
--as-is tests the program that is in the program drawer, without compiling.
--show (test) opens the report when the test is done.
--project FOLDER, before the command, says which project. Without it: the project that you are in.
The settings of this PC are in settings.toml, next to this file. Those of a project are in its folder,
in local\\project_settings.toml. See MANUAL.md.
"""
import argparse
import contextlib
import datetime
import fnmatch
import hashlib
import importlib
import io
import json
import os
import queue
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'toolchain'))      # the other Python files
import amos_indent
import amos_screen
import amos_text
import dos_screen
import keys_message
import projects
import results_page
import settings_text
import update
import video
import winuae
import whdload
import workbench
from winuae import Machine, WinuaeError

HERE = projects.HERE
# The start-up script of the machine for compiling and editing. It runs from the drive Tool:, a folder
# of the PC, and stays busy: 5 times a second it looks if there is a new script to run.
# "Run" starts that script on its own: "Execute" of an older Workbench would lose the place in this one.
# Without names such as ENV: the Amiga can ask to insert that disk, and then everything waits for a click.
START_UP = '''FailAt 21
{system}C/Assign SYS: {system}
SYS:C/Assign C: SYS:C
C:Assign S: SYS:S
C:Assign L: SYS:L
C:Assign LIBS: SYS:Libs
C:Assign DEVS: SYS:Devs
C:Assign FONTS: SYS:Fonts
C:MakeDir RAM:T
C:Assign T: RAM:T
C:MakeDir RAM:ENV
C:Assign ENV: RAM:ENV
C:MakeDir RAM:Clipboards
C:Assign CLIPS: RAM:Clipboards
If EXISTS SYS:Prefs/Env-Archive
C:Assign ENVARC: SYS:Prefs/Env-Archive
C:Copy ENVARC: RAM:ENV ALL QUIET
EndIf
If EXISTS SYS:Locale
C:Assign LOCALE: SYS:Locale
EndIf
Stack 200000
Echo >Tool:ready yes
Lab next
If EXISTS Tool:job
C:Rename Tool:job Tool:busy
Run >NIL: C:Execute Tool:busy
EndIf
Tool:pause
Skip next BACK
'''


class Problem(Exception):
    pass


# --- Settings ----------------------------------------------------------------------------

class Settings:
    def __init__(self, folder, texts=None):
        """Read the settings of this PC and of the project in this folder, or two texts that are not saved yet."""
        if not folder:
            raise Problem('Choose the folder of your project first.')
        self.folder, read = Path(folder).resolve(), []
        files = projects.PC, projects.file_of(self.folder)
        for number, file in enumerate(files):
            if texts is None and not file.exists():
                raise Problem(f'{file} is missing: make it with  amiga.py page')
            try:
                read.append(tomllib.loads(file.read_text(encoding='utf-8-sig') if texts is None else texts[number]))
            except tomllib.TOMLDecodeError as e:
                raise Problem(f'{file}: {e}')
        data, file = settings_text.together(*read), ' or '.join(f.name for f in files)
        try:
            project, self.compile, self.test = data['project'], data['compile'], data.get('test', {})
            self.winuae = self.on_pc(data['winuae']['program'])
            self.source = self.path(project['source'])
            self.drawer = self.path(project['drawer'])
            self.floppy_drawer = self.path(project.get('floppy_drawer')) or self.drawer
            self.program = project['program']
            self.extra_files = self.path(project.get('extra_files'))
            self.install_to = [self.path(p) for p in project.get('install_to', [])]
            self.output = self.path(project.get('output') or 'local/out')
            self.disk_images = self.path(project.get('disk_images'))
            self.compile_disk = self.on_pc(self.compile['disk'])
            self.profiles = data['winuae'].get('profiles', [])
            self.instead = {str(name).lower(): own for name, own in data['winuae'].get('instead', [])}
            self.tests = data.get('tests', {})
            self.indent = data.get('indent', {})
            self.whdload = data.get('whdload', {})
            logs = data.get('logs', {})
            self.collect, self.errors = logs.get('collect', []), logs.get('errors', [])
            self.compile['machine'], self.compile['system'], self.compile['amos'], self.compile['options']
        except KeyError as e:
            raise Problem(f'{file}: the setting {e} is missing')
        except (TypeError, ValueError):
            raise Problem(f"{file}: write instead as pairs of names, such as [['A500', 'My_A500']]")
        for name in 'winuae', 'source', 'drawer', 'program', 'output', 'compile_disk':
            if not getattr(self, name):
                raise Problem(f'{file}: the setting for {name} is empty')
        for names in self.collect, self.errors, self.profiles:
            if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
                raise Problem(f"{file}: write the names under [logs] and the profiles as a list, such as ['my_errors.log']")
        # Everything that the scripts make, side by side in one folder. Only the newest program is kept.
        self.results = self.output / 'results'
        self.built = self.output / 'compiled_program' / self.program
        self.on_disk = f'{self.drawer.name}/{self.program}'     # where the program is on a disk
        self.releases = self.output / 'release'
        self.disk_images = self.disk_images or self.output / 'hd_images'
        self.compiled_from = self.results / 'compiled_from.json'
        self.chosen = self.results / 'last_profile.txt'     # the hardware profile that Run used last
        self.running = self.results / 'running.json'
        self.compiler_running = self.results / 'compile_machine.json'
        self.compiler_lock, self.compiler_use = self.results / 'compile_machine.lock', None

    def path(self, text):
        return (self.folder / text).resolve() if text else None

    @staticmethod
    def on_pc(text):
        return (HERE / text).resolve() if text else None

    def configurations(self):
        return winuae.configurations(self.winuae)

    def own(self, name):
        """The hardware profile of this PC for a name in the project: the same name, or what was chosen instead."""
        return name if self.has(name) else self.instead.get(name.lower()) or name

    def has(self, name):
        return name.lower().endswith('.uae') or any(c['name'].lower() == name.lower() for c in self.configurations())

    def missing(self):
        """The names in the tests for which this PC has no hardware profile yet."""
        names = dict.fromkeys(m for t in self.tests.values() for m in t.get('machines') or [] if isinstance(m, str))
        return [m for m in names if not self.has(self.own(m))] if self.configurations() else []

    def machine(self, name):
        """The settings of a hardware profile: a configuration that you saved in WinUAE. The name can also be a path."""
        if name.lower().endswith('.uae'):
            own = self.on_pc(name)
        else:
            own = next((Path(c['path']) for c in self.configurations() if c['name'].lower() == name.lower()), None)
        if not own or not own.is_file():
            raise Problem(f'WinUAE has no configuration "{name}". Save it there under that name, or choose another hardware profile on the control page')
        extra = self.compile.get('extra', []) if name == self.compile['machine'] else []
        return winuae.machine_lines(own, self.winuae, extra)

    def run_machine(self):
        """The hardware profile for Run: the one that was used last, or else the first that does not compile."""
        with contextlib.suppress(OSError):
            last = self.chosen.read_text(encoding='utf-8')
            if last in self.profiles:
                return last
        return next((p for p in self.profiles if p != self.compile['machine']), self.compile['machine'])

    def kickstart(self, name):
        """The Kickstart ROM of a hardware profile. In a configuration its path can start at WinUAE."""
        lines = [line for line in self.machine(name) if line.startswith('kickstart_rom_file=')]
        rom = self.winuae.parent / (lines[-1].split('=', 1)[1].strip() if lines else '')
        if not rom.is_file():
            raise Problem(f'the Kickstart ROM of "{name}" is not there: {rom}. '
                          f'Choose the ROM in WinUAE and save the configuration')
        return rom

    def machines_of(self, test):
        """The hardware profiles that a test runs on."""
        several = self.tests.get(test, {}).get('machines') or []
        if not isinstance(several, list) or not all(isinstance(m, str) for m in several):
            raise Problem(f"test \"{test}\": write machines as a list, such as ['A500_Test']")
        if not several:
            raise Problem(f'test "{test}": choose at least one hardware profile to run on')
        return list(dict.fromkeys(map(self.own, several)))

    def floppy(self, test, must=True):
        """The floppy image that a test starts from, or None. With * in the name: the newest one."""
        name = self.tests.get(test, {}).get('floppy')
        if not name:
            return None
        if not isinstance(name, str) or not name.lower().endswith('.adf'):
            raise Problem(f'test "{test}": floppy must be the name of an .adf file, not {name!r}')
        place = self.folder / name
        found = [place] * place.is_file()
        if '*' in place.name:                      # there, or in the folders with a date that "release" makes
            found = [f for deep in ('', '????-??-??_??????/') for f in place.parent.glob(deep + place.name) if f.is_file()]
        if must and not found:
            raise Problem(f'test "{test}": there is no floppy image {place}. Make it first with the build script of your project')
        return max(found, key=lambda f: f.stat().st_mtime, default=None)

    def workbench(self, test):
        """The Workbench disk that a test starts from, or None. Without a choice of its own: the Workbench and AMOS disk."""
        one = self.tests.get(test, {})
        return (self.path(one.get('workbench_disk')) or self.compile_disk) if one.get('start') in ('workbench', 'whdload') else None

    def with_whdload(self, test):
        return self.tests.get(test, {}).get('start') == 'whdload'

    def started(self, with_whdload):
        """The drawer on the disk and what is opened in it."""
        return whdload.names(self.drawer.name, self.program) if with_whdload else (self.drawer.name, self.program)

    def new_run(self, name):
        while True:
            folder = self.results / f'{datetime.datetime.now():%Y-%m-%d_%H%M%S}_{name}'
            try:
                folder.mkdir(parents=True)
                return folder
            except FileExistsError:                # an earlier run was over in the same second
                time.sleep(0.2)

    def shown(self, path):
        """A path as VS Code can click on it: seen from the project folder."""
        try:
            return str(Path(path).relative_to(self.folder))
        except ValueError:
            return str(path)


def check(settings):
    problems = []
    for name, path in (('WinUAE', settings.winuae), ('the source', settings.source),
                       ('the program drawer', settings.drawer),
                       ('the program drawer for floppy', settings.floppy_drawer), ('the Workbench and AMOS disk', settings.compile_disk),
                       ('the folder with extra files', settings.extra_files)):
        if path and not path.exists():
            problems.append(f'{name} is not there: {path}')
    try:
        import amitools  # noqa: F401
    except ImportError:
        problems.append('amitools is missing: run  python -m pip install amitools')
    machines = {settings.compile['machine'], *settings.profiles}
    checks = [lambda m=m: settings.machine(m) for m in sorted(machines)]
    checks += [lambda t=t: [settings.machine(m) for m in settings.machines_of(t)] for t in settings.tests]
    checks += [lambda t=t: check_steps(t, settings.tests[t].get('steps', [])) for t in settings.tests]
    checks += [lambda t=t: Camera(t) for t in settings.tests.values()]
    checks += [lambda t=t: check_workbench(settings, t) for t in settings.tests if settings.workbench(t)]
    checks += [lambda: check_start_up(settings), lambda: check_program_place(settings), lambda: wrapper(settings),
               lambda: amos_screen.letters(settings.kickstart(settings.compile['machine']))]
    for one in checks:
        try:
            one()
        except (Problem, WinuaeError, amos_screen.Unreadable) as e:
            problems.append(str(e))
    if problems:
        raise Problem('\n'.join(dict.fromkeys(problems)))
    print(f'OK: everything that is needed for {settings.folder.name} is there')
    for name, one in settings.tests.items():
        if one.get('floppy') and not settings.floppy(name, must=False):
            print(f'Note: the floppy image of test "{name}" is not there yet: {one["floppy"]}')
    if 'VideoConfigurationVars' not in winuae.video_settings(settings.winuae):
        print('Note: no video codec chosen in WinUAE yet, so recording a video will not work. MANUAL.md says how, under "A codec, for video"')


def check_steps(test, steps):
    wrong = []
    for number, step in enumerate(steps, 1):
        try:
            winuae.parse(step)
        except WinuaeError as e:
            wrong.append(f'test "{test}", step {number}: {e}')
    if wrong:
        raise Problem('\n'.join(wrong))


def check_length(settings, test):
    """A test ends after its steps, or at the end of its video. Workbench has not started yet when it has neither."""
    one = settings.tests[test]
    if settings.workbench(test) and not one.get('floppy') and not one.get('steps') and one.get('video_to') is None:
        raise Problem(f'test "{test}" has no steps, so it would stop before Workbench has started. Add a step, for example "wait 120"')


def checked(folder, texts):
    """Check two texts with settings. Return (good, message)."""
    output = io.StringIO()
    try:
        with contextlib.redirect_stdout(output):
            check(Settings(folder, texts))
    except (Problem, WinuaeError, OSError) as e:
        return False, str(e)
    return True, output.getvalue().strip()


def check_start_up(settings):
    """The toolchain makes the start-up script of a disk, unless the extra files have their own."""
    script = settings.extra_files and settings.extra_files / 'S' / 'Startup-Sequence'
    if script and script.is_file() and b'\r' in script.read_bytes():
        raise Problem(f'{script} has Windows line ends (CRLF), which the Amiga cannot read: save it with LF')


def check_program_place(settings):
    """The compiled program is put in the drawer. A drawer with the same name is in the way."""
    name, place = settings.program, settings.drawer / settings.program
    for one in name, settings.drawer.name:
        if re.search(r'[/\\:"]', one) or len(one) > 30 or not one.isprintable() or one.encode('latin-1', 'ignore').decode('latin-1') != one:
            raise Problem(f'"{one}" cannot be a name on the Amiga: use at most 30 letters, digits and simple signs')
    if place.is_dir():
        raise Problem(f'the program cannot be called {name}: {place} is a drawer with the same name. '
                      'Change "Program name", or give the drawer another name')
    if not settings.drawer.is_dir():
        raise Problem(f'the program drawer is not there: {settings.drawer}')


def check_workbench(settings, test, disk_version=None):
    """Look if a test can start from Workbench on its hardware profiles. disk_version: when the disk was read already."""
    disk = settings.workbench(test)
    if not disk.exists():
        raise Problem(f'test "{test}": the Workbench disk is not there: {disk}')
    for name in settings.machines_of(test):
        rom = workbench.kickstart_version(settings.kickstart(name).read_bytes())
        if rom and rom < 36:
            raise Problem(f'test "{test}": a Workbench Test needs Kickstart 2.0 or newer, and {name} has {workbench.shown(rom)}')
        if rom and disk_version and rom < min(disk_version, 40):
            raise Problem(f'test "{test}": Workbench {workbench.shown(disk_version)} does not fit Kickstart {workbench.shown(rom)} of {name}')


def check_whdload(settings, test, there):
    """Look if the Workbench disk has what a WHDLoad Test needs. there: what prepare_workbench found."""
    if 'WHDLoad' not in there:
        raise Problem(f'test "{test}": WHDLoad is not in C: on the Workbench disk. Install it there (whdload.de), or choose another disk')
    for name in settings.machines_of(test):
        models = [line.partition('=')[2] for line in settings.machine(name) if line.startswith('cpu_model=')]
        fit = whdload.KICKSTARTS[:1] if models and models[-1].strip() in ('68000', '68010') else whdload.KICKSTARTS
        if not any(one in there and f'{one}.RTB' in there for one in fit):
            raise Problem(f'test "{test}": WHDLoad needs a Kickstart 3.1 file for {name}. Put {" or ".join(fit)}, and the file with '
                          'the same name and .RTB behind it, in Devs:Kickstarts on the Workbench disk')


def check_boot_block(name, image):
    """An Amiga only starts from a floppy with DOS at the start and a good checksum. Otherwise it asks for a disk."""
    total = 0
    for (long,) in struct.iter_unpack('>I', image[:1024]):
        total += long
        total = (total & 0xffffffff) + (total >> 32)
    if len(image) < 1024 or image[:3] != b'DOS' or total != 0xffffffff:
        raise Problem(f'an Amiga cannot start from {name}: it has no good boot block. The Amiga would only ask for a disk')


# --- The source --------------------------------------------------------------------------

def read_source(path):
    """Return the lines of a source file, and what is needed to write it back in the same form."""
    data = path.read_bytes()
    try:
        text, encoding = data.decode('utf-8'), 'utf-8'
    except UnicodeDecodeError:
        text, encoding = data.decode('latin-1'), 'latin-1'
    end = '\r\n' if '\r\n' in text else '\n'
    lines = text.replace('\r\n', '\n').split('\n')
    last = lines.pop() if lines[-1] == '' else None
    return lines, (encoding, end, last is not None)


def write_source(path, lines, form):
    encoding, end, closed = form
    new = path.with_name(path.name + '.new')
    new.write_bytes((end.join(lines) + (end if closed else '')).encode(encoding))
    new.replace(path)


def for_amiga(lines):
    try:
        return ('\n'.join(lines) + '\n').encode('latin-1')
    except UnicodeEncodeError as e:
        raise Problem(f'the source has a character that the Amiga does not know: {e.object[e.start]!r}')


# --- The compile machine -----------------------------------------------------------------

def start_amos_machine(settings, folder, disk=None, system=None):
    """Start a machine that gets its work through the drive Tool:, with a copy of the Workbench and AMOS disk, or another."""
    disk, system = disk or settings.compile_disk, system or settings.compile['system']
    tool = folder / 'tool'
    (tool / 'S').mkdir(parents=True)
    (tool / 'work').mkdir()
    (tool / 'uaecmd').write_bytes(winuae.UAECMD)
    (tool / 'pause').write_bytes(winuae.PAUSE)
    (tool / 'S' / 'Startup-Sequence').write_bytes(START_UP.format(system=system).encode('latin-1'))
    drives = [winuae.folder_drive(tool, 'Tool', 10)]
    if disk.is_dir():
        copy = shutil.copytree(disk, folder / 'amos_disk')
        drives.append(f"filesystem2=rw,{system.rstrip(':')}:System:{winuae.quoted(copy)},0")
    else:
        copy = shutil.copyfile(disk, folder / 'amos_disk.hdf')
        drives.append(winuae.disk_drive(copy, system.rstrip(':')))
    text = winuae.config('Compile and edit', settings.machine(settings.compile['machine']), drives)
    return Machine.start(settings.winuae, folder, text, listens=False)


def compile_machine(settings):
    """Return the compile machine. Start it if it is not open yet or if its settings changed."""
    if not settings.compiler_use:                  # until this command ends, another project does not close it
        settings.compiler_use = winuae.mark_in_use(settings.compiler_lock)
    close_other_compile_machines(settings)
    name = settings.compile['machine']
    disk = settings.compile_disk
    wanted = json.dumps([settings.machine(name), str(disk), disk.stat().st_mtime, settings.compile['system'],
                         str(settings.winuae)])
    folder = settings.results / 'compile_machine'
    if settings.compiler_running.exists():
        machine = Machine.load(settings.compiler_running)
        if machine.alive() and (folder / 'wanted').exists() and (folder / 'wanted').read_text() == wanted:
            return machine
    close_compile_machine(settings)
    print(f'Starting WinUAE for the compiler, on {name} ...', flush=True)
    folder.mkdir(parents=True, exist_ok=True)
    with without_pipe():
        machine = start_amos_machine(settings, folder)
        machine.save(settings.compiler_running)
        machine.wait_for(folder / 'tool' / 'ready', settings.compile.get('timeout', 180))
    (folder / 'wanted').write_text(wanted)
    return machine


@contextlib.contextmanager
def without_pipe():
    """A WinUAE that starts now does not get the pipe: that stays free for a test machine."""
    pipe = winuae.hold_pipe()
    try:
        yield
    finally:
        if pipe:
            winuae.kernel32().CloseHandle(pipe)


def close_compile_machine(settings, own=False):
    """Close it and delete its folder. own: the command "edit" closes its own machine."""
    folder = settings.results / 'compile_machine'
    if settings.compiler_running.exists():
        machine = Machine.load(settings.compiler_running)
        editing = machine.alive() and (folder / 'tool' / 'editor').exists() and not (folder / 'tool' / 'closed').exists()
        machine.stop()
        settings.compiler_running.unlink()
        # The command "edit" still has to collect what the program wrote. It does that when WinUAE is gone.
        end = time.time() + 15
        while editing and not own and not (folder / 'collected').exists() and time.time() < end:
            time.sleep(0.1)
    empty(folder)


def close_when_ready(settings):
    """Close the compile machine after the work, unless the user keeps it open. Not when another command uses it or AMOS is open in it."""
    if settings.compile.get('keep_open', False) or not settings.compiler_running.exists():
        return
    if settings.compiler_use:
        settings.compiler_use.close()
        settings.compiler_use = None
    tool = settings.results / 'compile_machine' / 'tool'
    with winuae.when_free(settings.compiler_lock) as free:
        if free and ((tool / 'closed').exists() or not (tool / 'editor').exists()):
            close_compile_machine(settings)


def close_other_compile_machines(settings):
    """Close the ones of other projects: together they make the PC slow. Not when a command uses it or AMOS is open in it."""
    for folder in projects.known():
        if folder == settings.folder:
            continue
        with contextlib.suppress(Problem, WinuaeError, OSError, ValueError):
            other = Settings(folder)
            if not other.compiler_running.exists() or not Machine.load(other.compiler_running).alive():
                continue
            with winuae.when_free(other.compiler_lock) as free:
                tool = other.results / 'compile_machine' / 'tool'
                if free and ((tool / 'closed').exists() or not (tool / 'editor').exists()):
                    print(f'Closing the WinUAE of the compiler of {folder.name}: it is not in use', flush=True)
                    close_compile_machine(other)


def empty(folder):
    """Delete a folder that a WinUAE used."""
    # WinUAE can mark a drawer read-only, and Windows does not delete it then.
    for path in [folder, *folder.rglob('*')] if folder.exists() else []:
        path.chmod(0o777)
    for _ in range(20):                            # a file can stay in use for a moment after WinUAE stopped
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return
        time.sleep(0.5)
    raise Problem(f'cannot empty {folder}: is another program using it?')


def run_job(settings, machine, commands, files):
    """Compile something: put the files in Tool:work, run the commands there and wait. files can also be a folder."""
    work = machine.folder / 'tool' / 'work'
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(exist_ok=True)
    if isinstance(files, Path):
        shutil.copytree(files, work, dirs_exist_ok=True)
    else:
        write_files(work, files)
    try:
        machine.job(['CD Tool:work', *commands], settings.compile.get('timeout', 180))
    except WinuaeError:
        machine.stop()                             # the next build starts a new one
        raise


def compiler(settings, output, parameters):
    return f"{settings.compile['amos']}/APSystem/APCmp >Tool:{output} {parameters}"


def clean_log(data):
    """Remove the colour codes and the progress counters from what the compiler wrote."""
    text = re.sub(r'(\x1b\[|\x9b)[0-9;]*[ -/]*[@-~]', '', data.decode('latin-1'))
    return '\n'.join(line.split('\r')[-1] if not line.endswith('\r') else line.rstrip('\r').split('\r')[-1]
                     for line in text.split('\n')).strip()


def error_line(log, lines):
    """Return (line number, message) of an error in the log of the compiler."""
    found = re.search(r'^(.*?) at line (\d+)(?:: ?(.*))?\.?\s*$', log, re.M)
    if not found:
        return None
    # The compiler counts one line too many in a text file.
    number = max(1, min(int(found[2]) - 1, len(lines)))
    place = f' (">>>" marks the place: {found[3].strip()})' if found[3] else ''
    return number, found[1].strip() + place


def fail_on_error(settings, log_file, program, lines):
    log = clean_log(log_file.read_bytes()) if log_file.exists() else ''
    if program.exists() and program.stat().st_size and not error_line(log, lines):
        return
    error = error_line(log, lines)
    if error:
        raise Problem(f'{settings.shown(settings.source)}:{error[0]}: error: {error[1]}')
    raise Problem(f'the compiler made no program. It wrote:\n{log or "(nothing)"}')


def fingerprint(settings, lines):
    return hashlib.sha256(for_amiga(lines) + settings.compile['options'].encode()).hexdigest()


def build(settings, install=False):
    try:
        compile_program(settings)
    finally:
        close_when_ready(settings)
    if install:
        for place in settings.install_to:
            shutil.copyfile(settings.built, place)
            print(f'Installed: {settings.shown(place)}')


def compile_program(settings):
    lines, _ = read_source(settings.source)
    machine = compile_machine(settings)
    print(f'Compiling {settings.shown(settings.source)} ...', flush=True)
    began, tool = time.time(), machine.folder / 'tool'
    (tool / 'compile.log').unlink(missing_ok=True)
    run_job(settings, machine, [compiler(settings, 'compile.log',
                                         f"FROM program.asc TO program {settings.compile['options']}")],
            {'program.asc': for_amiga(lines)})
    program = tool / 'work' / 'program'
    fail_on_error(settings, tool / 'compile.log', program, lines)
    settings.built.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(program, settings.built)
    info = {'source': fingerprint(settings, lines), 'bytes': program.stat().st_size}
    settings.compiled_from.parent.mkdir(parents=True, exist_ok=True)
    settings.compiled_from.write_text(json.dumps(info))
    print(f'OK: {settings.shown(settings.built)}, {info["bytes"]} bytes, {time.time() - began:.0f} seconds')


def build_if_needed(settings):
    info = settings.compiled_from
    lines, _ = read_source(settings.source)
    if settings.built.exists() and info.exists() \
            and json.loads(info.read_text())['source'] == fingerprint(settings, lines):
        print('Your source has not changed, so it was not compiled again')
    else:
        build(settings)


# --- The disks ---------------------------------------------------------------------------

def xdf(image, *command, tool='xdftool'):
    tool = importlib.import_module(f'amitools.tools.{tool}')
    said = io.StringIO()
    with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
        try:
            code = tool.main([str(image), *map(str, command)])
        except SystemExit as e:
            code = e.code
    if code:
        raise Problem(f'{image}: {said.getvalue().strip()}')


def files_in(folder):
    return {f.relative_to(folder).as_posix(): f.read_bytes() for f in Path(folder).rglob('*') if f.is_file()}


def files_on(image):
    with tempfile.TemporaryDirectory() as t:
        xdf(image, 'unpack', t)
        return files_in(next(p for p in Path(t).iterdir() if p.is_dir()))


def icon_of(settings):
    """The icon of the program, or a standard one if it has none yet."""
    icon = settings.drawer / f'{settings.program}.info'
    return icon.read_bytes() if icon.is_file() else workbench.standard_icon(workbench.MONITOR)


def say_icon(settings):
    """Say that a standard icon is used."""
    if not (settings.drawer / f'{settings.program}.info').is_file():
        print(f'Note: your program has no icon yet, so it gets a standard one. Put your own in the program drawer, as {settings.program}.info', flush=True)


def drawer_icon(settings):
    """The icon of the program drawer, or a standard one. Without an icon Workbench does not show the drawer."""
    icon = settings.drawer.with_name(f'{settings.drawer.name}.info')
    return icon.read_bytes() if icon.is_file() else workbench.standard_icon(workbench.DRAWER, drawer=True)


def disk_folder(settings, folder, program, drawer_only=False, floppy=False):
    """Make a folder with what comes on a disk: the program drawer with this program in it, its icon, the extra
    files and a start-up script. drawer_only: without what is only needed to start the Amiga from it."""
    folder.mkdir()
    if settings.extra_files and not drawer_only:
        shutil.copytree(settings.extra_files, folder, dirs_exist_ok=True)
    own = settings.floppy_drawer if floppy else settings.drawer
    drawer = folder / own.name
    shutil.copytree(own, drawer, dirs_exist_ok=True)
    (drawer / settings.program).write_bytes(program)
    icon = own.with_name(f'{own.name}.info')
    if icon.is_file():
        shutil.copyfile(icon, folder / icon.name)
    if not floppy:                                 # a floppy starts by itself, and can be full
        for place, data in (folder / icon.name, drawer_icon(settings)), (drawer / f'{settings.program}.info', icon_of(settings)):
            if not place.exists():
                place.write_bytes(data)
    if not drawer_only and not (folder / 'S' / 'Startup-Sequence').exists():
        script = workbench.START_UP.format(drawer=workbench.quoted(drawer.name), program=workbench.quoted(settings.program))
        write_files(folder, {'S/Startup-Sequence': script.encode('latin-1')})
        if not (folder / 'C' / 'CD').exists():     # Kickstart 1.3 does not have it in its Shell
            write_files(folder, {'C/CD': workbench.CD})
    return folder


def wrapper(settings):
    """The WHDLoad slave for this program."""
    own = settings.whdload
    try:
        return whdload.slave(own.get('name') or settings.program, own.get('about') or '',
                             own.get('chip_kb', 1024), own.get('other_kb', 1024))
    except whdload.Wrong as e:
        raise Problem(str(e))


def files_to_come(settings, testing=False):
    """The files that the program writes, as far as the settings name them. The WHDLoad version has them already, empty.

    With less than 4 MB free, WHDLoad (19.1 and 21.0) hangs after a program that made a new file: it does not save any
    file, and does not give the memory back. With a file that is there already, all is well.
    """
    names = [name.replace('\\', '/') for name in [*settings.collect, *settings.errors] if not re.search(r'[*?\[:]', name)]
    return [*names, *[whdload.STARTED] * testing]


def whdload_folder(settings, folder, program, testing=True):
    """Make a folder with the WHDLoad version of the program. testing: it also writes a file when WHDLoad has started it."""
    name, slave = settings.started(True)
    data = folder / name / whdload.DATA
    data.mkdir(parents=True)
    if settings.extra_files:
        shutil.copytree(settings.extra_files, data, dirs_exist_ok=True)
    shutil.copytree(settings.drawer, data, dirs_exist_ok=True)
    (data / settings.program).write_bytes(program)
    for file in files_to_come(settings, testing):
        (data / file).parent.mkdir(parents=True, exist_ok=True)
        (data / file).touch()                      # it keeps a file that is there already
    script = whdload.START_UP.format(program=workbench.quoted(settings.program))
    write_files(data, {'S/Startup-Sequence': ((f'Echo >{whdload.STARTED} "ready"\n' if testing else '') + script).encode('latin-1')})
    (folder / name / slave).write_bytes(wrapper(settings))
    try:
        (folder / name / f'{slave}.info').write_bytes(whdload.project_icon(icon_of(settings), slave))
    except whdload.Wrong as e:
        raise Problem(str(e))
    (folder / f'{name}.info').write_bytes(drawer_icon(settings))
    return folder


def blocks_of(folder):
    """The blocks of 512 bytes that a folder needs on a disk with the old file system (OFS)."""
    total = 0
    for f in folder.rglob('*'):
        data = 0 if f.is_dir() else -(-f.stat().st_size // 488)
        total += 1 + data + max(0, -(-data // 72) - 1)
    return total


def write_image(image, folder, name, create=()):
    """Put a folder on a new disk image that starts the Amiga, and read it back. Return its files."""
    command = ['create', *create, '+', 'format', name, 'ofs', '+', 'boot', 'install', 'boot1x']
    for f in sorted(folder.rglob('*'), key=lambda p: (len(p.parts), p.as_posix())):
        place = f.relative_to(folder).as_posix()
        command += ['+', *(('makedir', place) if f.is_dir() else ('write', f, place))]
    xdf(image, *command)
    files = files_in(folder)
    if files_on(image) != files:
        raise Problem(f'{image} does not hold the right files')
    return files


def make_hard_disk(settings, image, program, name='Test', more=None, make=disk_folder):
    """Make a hard disk image with the program. It is large enough for its files, with free space for what the program writes."""
    with tempfile.TemporaryDirectory() as t:
        folder = make(settings, Path(t) / 'disk', program)
        write_files(folder, more or {})
        size = max(settings.test.get('disk_mb') or 12, blocks_of(folder) // 2000 + 6)
        write_image(image, folder, name, [f'size={size}Mi'])


def new_name(settings, folder, end):
    """A name with the date and time for something to keep: an older one may be in use."""
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f'{settings.program}_{datetime.datetime.now():%Y-%m-%d_%H%M%S}{end}'


def release_name(settings, end):
    """A file to share or publish, in a new folder with the date and time. Its name goes to an Amiga: at most 30 characters."""
    folder = settings.releases / f'{datetime.datetime.now():%Y-%m-%d_%H%M%S}'
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f'{settings.program[:30 - len(end)].rstrip(" .")}{end}'


def make_card(image, disk):
    """Put a hard disk image behind a partition table (RDB), so that a real Amiga can start from it on a memory card."""
    track, table = 2 * 32, 2                       # the blocks in a cylinder of 32 KB, and the cylinders of the table
    data = disk.read_bytes()
    xdf(image, 'create', f'chs={len(data) // (track * 512) + table},2,32', '+', 'init', f'rdb_cyls={table}', '+',
        'addimg', disk, f'start={table}', 'name=DH0', 'bootable=true', 'pri=0', 'max_transfer=0x1fe00', 'mask=0x7ffffffe', 'num_buffer=30',
        tool='rdbtool')
    made = image.read_bytes()
    if made[table * track * 512:] != data or workbench.partitions(image) != ['DH0']:
        raise Problem(f'{image} does not hold the right disk')


def make_disk(settings, card=False):
    """Save a hard disk image, or the same as an image for a memory card."""
    check_start_up(settings)
    check_program_place(settings)
    program = program_to_test(settings, False)
    image = new_name(settings, settings.disk_images, '_memory_card.img' if card else '.hdf')
    if not card:
        make_hard_disk(settings, image, program, settings.drawer.name)
        return print(f'Hard disk image: {image}')
    with tempfile.TemporaryDirectory() as t:
        disk = Path(t) / 'disk.hdf'
        make_hard_disk(settings, disk, program, settings.drawer.name)
        make_card(image, disk)
    print(f'Memory card image: {image}\nWrite it to the card with Win32 Disk Imager or balenaEtcher. This erases everything on the card. '
          'Copying the file to the card does not work')


# --- To share or publish -----------------------------------------------------------------

FLOPPY = 1756                                      # the blocks for files on a floppy of 880 KB
NO_LHA = ('the archive is made with LhA on the Amiga, and it is not in C: on your Workbench and AMOS disk. Download lha.run once from '
          'https://aminet.net/package/util/arc/lha (with the button Download), and put it in {place}. Your own disk is not changed')


def release(settings, kind):
    """Make an LHA archive, a floppy image, or an LHA archive for WHDLoad with the program drawer and the newest program."""
    check_program_place(settings)
    if kind == 'adf':
        check_start_up(settings)
        if not settings.floppy_drawer.is_dir():
            raise Problem(f'the program drawer for floppy is not there: {settings.floppy_drawer}')
    if kind == 'whdload':
        wrapper(settings)                          # look if its settings are right, before compiling
    program = program_to_test(settings, False)
    if kind != 'adf':
        say_icon(settings)
    with tempfile.TemporaryDirectory() as t:
        if kind == 'whdload':
            make_lha(settings, whdload_folder(settings, Path(t) / 'disk', program, testing=False), '_WHDLoad.lha')
            print(f'A user needs WHDLoad with Kickstart 3.1, and about 4 MB of Fast RAM. The icon to open is {settings.started(True)[1]}')
            names = files_to_come(settings)
            return print(f'Files that the program writes, in the archive already: {", ".join(names) or "none"}. Does it write other files too, '
                         'such as high scores? Name them under Settings, Log files, or WHDLoad can hang after the program has ended')
        folder = disk_folder(settings, Path(t) / 'disk', program, drawer_only=kind == 'lha', floppy=kind == 'adf')
        if kind == 'lha':
            return make_lha(settings, folder)
        need = blocks_of(folder)
        if need > FLOPPY:
            raise Problem(f'your program and its files do not fit on one floppy: they need {-(-need // 2)} KB, and a floppy has room for '
                          f'{FLOPPY // 2} KB. Make a second program drawer with packed files, and choose it under Settings, Paths, More options')
        image = release_name(settings, '.adf')
        write_image(image, folder, settings.floppy_drawer.name)
    print(f'Floppy image: {image}\nIt has {need // 2} KB of files, and {(FLOPPY - need) // 2} KB is free')


def make_lha(settings, folder, end='.lha'):
    """Pack a folder with LhA on the Amiga. Then unpack the archive there, and compare all files."""
    try:
        pack(settings, folder, end)
    finally:
        close_when_ready(settings)


def pack(settings, folder, end):
    machine, own = compile_machine(settings), HERE / 'lha.run'
    work = machine.folder / 'tool' / 'work'
    names = ' '.join(f'"{f.name}"' for f in sorted(folder.iterdir()))
    print('Packing with LhA on the Amiga ...', flush=True)
    with tempfile.TemporaryDirectory() as t:
        shutil.copytree(folder, Path(t) / 'all' / 'pack')
        for name in 'lha', 'back':
            (Path(t) / 'all' / name).mkdir()
        if own.is_file():
            shutil.copyfile(own, Path(t) / 'all' / 'lha' / 'lha.run')
        run_job(settings, machine, [
            'CD Tool:work/lha',
            'If EXISTS C:LhA', 'C:Copy C:LhA Tool:work/lha/LhA QUIET', 'Else',
            'If EXISTS lha.run', 'lha.run >NIL:', 'C:Copy lha_68k LhA QUIET', 'EndIf', 'EndIf',
            'If EXISTS LhA',
            'CD Tool:work/pack', f'Tool:work/lha/LhA >Tool:lha.log -r -e a Tool:work/new.lha {names}',
            'CD Tool:work/back', 'Tool:work/lha/LhA >>Tool:lha.log x Tool:work/new.lha',
            'EndIf'], Path(t) / 'all')
    if not (work / 'lha' / 'LhA').exists():
        raise Problem(NO_LHA.format(place=HERE))
    made, files = work / 'new.lha', files_in(folder)
    if not made.exists() or files_in(work / 'back') != files:
        log = machine.folder / 'tool' / 'lha.log'
        raise Problem('the archive is not right. LhA wrote:\n' + (clean_log(log.read_bytes()) if log.exists() else '(nothing)'))
    archive = release_name(settings, end)
    shutil.copyfile(made, archive)
    print(f'LHA archive: {archive}\nIt has {len(files)} files, {archive.stat().st_size // 1024} KB. It was unpacked again on the Amiga, and all files are the same')


# --- A Workbench disk for tests ----------------------------------------------------------

def prepare_workbench(settings, disk):
    """Make a copy of a Workbench disk once, with one line more in S:User-Startup. Every test starts from a copy of that copy.

    Return {'path', 'device', 'by_script', 'version', 'whdload'}; the last one is what WHDLoad needs and is there.
    """
    files = [f.stat() for f in (disk.rglob('*') if disk.is_dir() else [disk])]     # a file that was added can have an old date
    wanted = json.dumps([str(disk), max((f.st_mtime for f in files), default=0), len(files), sum(f.st_size for f in files), workbench.LINE, workbench.TEST_START, whdload.NOT_IN_TESTS])
    place = settings.results / 'workbench_copies' / hashlib.sha256(str(disk).lower().encode()).hexdigest()[:12]
    about = place / 'about.json'
    if about.exists():
        known = json.loads(about.read_text())
        if known['wanted'] == wanted and Path(known['path']).exists():
            return known
    empty(place)
    print(f'Preparing a copy of your Workbench disk for tests: {disk.name} ...', flush=True)
    place.mkdir(parents=True)
    names = [] if disk.is_dir() else workbench.partitions(disk)
    device = names[0] if names else settings.compile['system'].rstrip(':') if disk == settings.compile_disk else 'DH0'
    with without_pipe():
        machine = start_amos_machine(settings, place, disk, f'{device}:')
        try:
            tool, wait = place / 'tool', settings.compile.get('timeout', 180)
            machine.wait_for(tool / 'ready', wait)
            machine.job([line for name in ('Libs/workbench.library', 'Libs/version.library', 'S/User-Startup', 'S/WHDLoad.prefs')
                         for line in (f'If EXISTS SYS:{name}', f'C:Copy SYS:{name} Tool:work QUIET', 'EndIf')]
                        + [line for place in ('C/WHDLoad', *(f'Devs/Kickstarts/{k}{end}' for k in whdload.KICKSTARTS for end in ('', '.RTB')))
                           for line in (f'If EXISTS SYS:{place}', f'Echo >Tool:work/{place.rpartition("/")[2]} "yes"', 'EndIf')], wait)
            library, version, script, prefs = ((tool / 'work' / name).read_bytes() if (tool / 'work' / name).exists() else b''
                                        for name in ('workbench.library', 'version.library', 'User-Startup', 'WHDLoad.prefs'))
            by_script = workbench.can_be_worked(library)
            there = [name for name in ('WHDLoad', *(k + end for k in whdload.KICKSTARTS for end in ('', '.RTB')))
                     if (tool / 'work' / name).exists()]
            for name in 'User-Startup', 'WHDLoad.prefs':
                (tool / 'work' / name).unlink(missing_ok=True)
            write_files(tool / 'work', {
                'User-Startup': workbench.with_line(script, by_script), 'WHDLoad.prefs': whdload.prefs(prefs),
                'Test-Start': (workbench.TEST_START if by_script else workbench.OLD_TEST_START).encode()})
            machine.job(['C:Copy Tool:work/User-Startup SYS:S/User-Startup QUIET', 'C:Copy Tool:work/Test-Start SYS:S/Test-Start QUIET',
                         *['C:Copy Tool:work/WHDLoad.prefs SYS:S/WHDLoad.prefs QUIET'] * ('WHDLoad' in there),
                         'C:Wait 4'], wait)         # the Amiga writes the last blocks a moment later
        finally:
            machine.stop()
    empty(tool)
    path = place / ('amos_disk' if disk.is_dir() else 'amos_disk.hdf')
    known = {'wanted': wanted, 'path': str(path), 'device': device, 'by_script': by_script, 'version': workbench.version_of(version),
             'whdload': there}
    about.write_text(json.dumps(known, indent=1))
    return known


def workbench_drive(run, bench):
    """A fresh copy of the prepared Workbench disk, as the disk that starts the Amiga."""
    path = Path(bench['path'])
    if path.is_dir():
        copy = shutil.copytree(path, run / 'workbench')
        return f"filesystem2=rw,{bench['device']}:Workbench:{winuae.quoted(copy)},0"
    return winuae.disk_drive(shutil.copyfile(path, run / 'workbench.hdf'), bench['device'])


def files_to_start(settings, bench, with_whdload):
    """The files on the hard disk image that start the program from Workbench."""
    if with_whdload:
        drawer, program = settings.started(True)
        icon = whdload.project_icon(icon_of(settings), program)
        return workbench.files_for(drawer, program, bench['by_script'], icon)
    icon = settings.drawer / f'{settings.program}.info'
    others = [f.name for f in settings.drawer.glob('*.info') if f != icon]
    return workbench.files_for(settings.drawer.name, settings.program, bench['by_script'], icon_of(settings), others)


# --- Log files of the program ------------------------------------------------------------

def is_log(name, patterns):
    """Look if a file is in a list of [logs]. A name without a drawer fits in every drawer."""
    name = name.lower()
    for pattern in patterns:
        pattern = pattern.replace('\\', '/').lower()
        if fnmatch.fnmatchcase(name if '/' in pattern else name.rpartition('/')[2], pattern):
            return True
    return False


def show_error_file(name, data):
    text = data[-4000:].decode('latin-1').replace('\r', '').rstrip()
    print(f'ERROR: the program wrote {name}:\n{text}\n', flush=True)


def report(settings, run, files):
    """Show the error files that a run wrote and say where the other logs are. Return the error files."""
    errors = [name for name in sorted(files) if is_log(name, settings.errors)]
    for name in sorted(files):
        if name not in errors and is_log(name, settings.collect):
            print(f"Log: {run / 'files' / name}")
    for name in errors:
        show_error_file(name, files[name])
    return errors


class EditorLogs:
    """The log files that the program writes when it runs in the AMOS editor."""

    def __init__(self, settings, place):
        self.settings, self.place = settings, place
        self.drawer = settings.drawer.name
        self.before = self.read()
        self.last, self.shown = self.before, dict(self.before)

    def read(self):
        found = {}
        for f in self.place.rglob('*'):
            name = f.relative_to(self.place).as_posix()
            name = f'{self.drawer}/{name}'
            if is_log(name, [*self.settings.collect, *self.settings.errors]):
                with contextlib.suppress(OSError):     # the Amiga is writing it: next time
                    if f.is_file():
                        found[name] = f.read_bytes()
        return found

    def look(self):
        """Show an error file as soon as it is complete: when it is the same two times."""
        now = self.read()
        for name, data in now.items():
            old = self.shown.get(name, b'')
            if is_log(name, self.settings.errors) and data and data != old and data == self.last.get(name):
                show_error_file(name, data[len(old):] if data.startswith(old) else data)
                self.shown[name] = data
        self.last = now

    def keep(self, run=None):
        """Copy what was written to the results. Return those files and their folder."""
        files = {name: data for name, data in self.read().items() if data != self.before.get(name)}
        if files:
            run = run or self.settings.new_run('edit')
            write_files(run / 'files', files)
        return files, run


def write_files(folder, files):
    for name, data in files.items():
        place = folder / name
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_bytes(data)


# --- Testing -----------------------------------------------------------------------------

def program_to_test(settings, as_is):
    """Compile if needed and return the program. A test keeps using this one, also when you compile again."""
    if not as_is:
        build_if_needed(settings)
    program = settings.drawer / settings.program if as_is else settings.built
    if not program.is_file():
        raise Problem(f'the program is not there: {program}')
    return program.read_bytes()


def start_test(settings, name, program, chosen, floppy=None, playing=False, bench=None):
    """Start a machine from a new hard disk image with the program, from Workbench, or from a copy of a floppy image."""
    lines = settings.machine(chosen)
    if winuae.pipe_exists():
        raise Problem('a test machine is already open: close it, or use  amiga.py stop')
    if floppy:
        program = floppy.read_bytes()
        check_boot_block(floppy.name, program)
    else:
        check_start_up(settings)
        check_program_place(settings)
    run, with_whdload = settings.new_run('run' if name == 'live' else name), bool(bench) and settings.with_whdload(name)
    if floppy:
        for copy in 'test.adf', 'before.adf':      # one to use, and one to see later what the program wrote
            (run / copy).write_bytes(program)
        drives = winuae.floppy_drive(run / 'test.adf', lines)
    elif bench:                                    # the disk with the program is the second one, and does not start the Amiga
        make_hard_disk(settings, run / 'test.hdf', program, more=files_to_start(settings, bench, with_whdload),
                       make=whdload_folder if with_whdload else disk_folder)
        drives = [workbench_drive(run, bench), winuae.disk_drive(run / 'test.hdf', 'DH7', -128)]
    else:
        make_hard_disk(settings, run / 'test.hdf', program)
        drives = [winuae.disk_drive(run / 'test.hdf', 'DH0')]
    print(f'Starting WinUAE on {chosen}{f" from {floppy.name}" if floppy else ""} ...', flush=True)
    window = {}                                    # Run keeps its sound and its window
    if name != 'live':
        window = {'silent': settings.test.get('silent', True), 'minimized': settings.test.get('minimized', False)}
        winuae.stay_awake()
    machine = Machine.start(settings.winuae, run, winuae.config('Test', lines, drives, playing, **window))
    machine.save(settings.running)
    if window:
        machine.full_speed()
    (run / 'test.json').write_text(json.dumps({       # what exactly was tested
        'test': name, 'machine': chosen, 'program': floppy.name if floppy else settings.program,
        **({'workbench': 'script' if bench['by_script'] else 'WBStartup', 'device': bench['device'], 'disk': bench['path'],
            **({'whdload': True} if with_whdload else {})} if bench else {}),
        'sha256': hashlib.sha256(program).hexdigest()}, indent=1))
    return machine


class Camera:
    """Makes screenshots at a fixed distance and a video from one moment to another, while the steps go on.

    The settings of a test are screenshots_every, video_from and video_to: seconds after the start of the steps.
    """

    def __init__(self, test):
        self.every, self.first, self.last = (test.get(k) for k in ('screenshots_every', 'video_from', 'video_to'))
        for name in 'screenshots_every', 'video_from', 'video_to':
            value = test.get(name)
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0):
                raise Problem(f'{name} must be a number of seconds, not {value!r}')
        if self.every is not None and self.every < 0.5:
            raise Problem('screenshots_every must be 0.5 or more: for more pictures use a video')
        self.films = self.first is not None or self.last is not None
        self.first = self.first or 0
        if self.last is not None and self.last <= self.first:
            raise Problem('video_to must be later than video_from')
        self.start, self.shot, self.state = time.time(), self.every, 'before' if self.films else 'done'

    def begin(self):
        self.start = time.time()

    def next(self):
        """The time of the next thing to do, or None."""
        times = [self.shot] if self.every else []
        if self.state == 'before':
            times.append(self.first)
        elif self.state == 'on' and self.last is not None:
            times.append(self.last)
        return self.start + min(times) if times else None

    def look(self, machine):
        """Do what has to be done now."""
        now = time.time() - self.start
        if self.state == 'before' and now >= self.first:
            machine.video(True)
            self.state = 'on'
            print(f'  (video on at {now:.0f} seconds)', flush=True)
        if self.state == 'on' and self.last is not None and now >= self.last:
            machine.video(False)
            self.state = 'done'
            print(f'  (video off at {now:.0f} seconds)', flush=True)
        if self.every and now >= self.shot:
            machine.picture(f'{self.shot:06.1f}_seconds'.replace('.0_', '_'))
            now = time.time() - self.start
            while self.shot <= now:                # a moment that has passed already is left out
                self.shot += self.every

    def wait(self, machine, seconds):
        end = time.time() + seconds
        while (left := end - time.time()) > 0:
            due = self.next()
            pause = left if due is None else min(left, due - time.time())
            if pause > 0:
                machine.do(f'wait {pause:.3f}')
            self.look(machine)

    def finish(self, machine):
        """The steps are done. Go on until the end of the video."""
        if self.state != 'done' and self.last is not None:
            self.wait(machine, self.start + self.last - time.time())
            self.look(machine)
        if self.state == 'on':
            machine.video(False)


def do_steps(settings, machine, steps, camera=None):
    for step in steps:
        winuae.parse(step)                         # first look at all of them
    try:
        if camera:
            camera.begin()
        for step in steps:
            print(f'  {step}', flush=True)
            word, value = winuae.parse(step)
            if camera and word == 'wait':
                camera.wait(machine, value)
            else:
                machine.do(step)
                if camera:
                    camera.look(machine)
        if camera:
            camera.finish(machine)
    finally:
        if settings.running.exists():
            machine.save(settings.running)


def tidy(run):
    """Put the screenshots in the folder Screenshots, and the files of WinUAE itself in the folder WinUAE."""
    for f in list(run.iterdir()):
        if f.is_file() and f.name not in ('test.json', 'results.html'):
            place = run / ('Screenshots' if f.suffix == '.png' else 'WinUAE')
            place.mkdir(exist_ok=True)
            f.replace(place / f.name)
    if (run / 'Videos').is_dir() and not any((run / 'Videos').iterdir()):
        (run / 'Videos').rmdir()


def playable(run):
    """Make an .mp4 next to each .avi, because a browser cannot play an .avi."""
    for f in sorted((run / 'Videos').glob('*.avi')):
        try:
            video.to_mp4(f)
        except (video.NotPossible, OSError) as e:
            print(f'{f.name} stays an .avi: {e}')


NO_WHDLOAD = ('WHDLoad did not start your program, or it hung after your program had ended. The screenshots show which. If it did not start, there is often '
              'not enough memory: the WHDLoad version needs about 4 MB of Fast RAM. If it hung, name all files that your program writes under Settings, Log files')


def new_files(settings, run):
    """The files that the program made or changed on its disk."""
    if (run / 'test.adf').exists():
        try:
            before = files_on(run / 'before.adf')
            return {name: data for name, data in files_on(run / 'test.adf').items() if before.get(name) != data}
        except Exception as e:                     # not every floppy has files that can be read
            print(f'Note: the files on the floppy could not be read, so there are no log files: {e}')
            return {}
    with tempfile.TemporaryDirectory() as t:
        about = json.loads((run / 'test.json').read_text())
        with_whdload = about.get('whdload', False)
        before = files_in((whdload_folder if with_whdload else disk_folder)(settings, Path(t) / 'disk', b''))
    now, (drawer, opened) = files_on(run / 'test.hdf'), settings.started(with_whdload)
    if about.get('workbench') == 'WBStartup':      # there the program ran from a copy in that drawer
        try:
            old = in_startup_drawer(Path(about['disk']), about['device'])
            for name, data in in_startup_drawer(run / ('workbench' if (run / 'workbench').is_dir() else 'workbench.hdf'), about['device']).items():
                if name not in old and name != f'{opened}.info':
                    now[f'{drawer}/{name}'] = data
        except Exception as e:                     # a disk with another file system
            print(f'Note: the drawer WBStartup could not be read, so there are no log files: {e}')
    if with_whdload:                               # give the files the same place as in the other tests
        inside = f'{drawer}/{whdload.DATA}/'
        if now.get(workbench.LOG, b'').strip() == b'ready' and not now.pop(inside + whdload.STARTED, None):
            now[workbench.LOG] = NO_WHDLOAD.encode()
        before, now = ({name.replace(inside, f'{settings.drawer.name}/', 1): data for name, data in files.items()
                        if name.startswith(inside) or name in workbench.OWN} for files in (before, now))
    if workbench.LOG in now:                       # for the page, not a file of the program
        (run / 'start.log').write_bytes(now[workbench.LOG])
    return {name: data for name, data in now.items()
            if name != settings.on_disk and name not in workbench.OWN and before.get(name) != data}


def in_startup_drawer(disk, device):
    """The files in WBStartup on a Workbench disk."""
    if disk.is_dir():
        return files_in(disk / 'WBStartup')
    with tempfile.TemporaryDirectory() as t:
        part = ['open', f'part={device}', '+'] if workbench.partitions(disk) else []
        xdf(disk, *part, 'read', 'WBStartup', t)
        return files_in(Path(t) / 'WBStartup')


def stop_test(settings, machine):
    """Stop WinUAE, then read from its disk what the program wrote. Return its error files."""
    try:
        machine.stop()
    finally:
        settings.running.unlink(missing_ok=True)
    run = machine.folder
    files = new_files(settings, run)
    write_files(run / 'files', files)
    for image in 'test.hdf', 'test.adf', 'before.adf', 'workbench.hdf':
        (run / image).unlink(missing_ok=True)
    empty(run / 'workbench')
    tidy(run)
    playable(run)
    print(f'Results in {run}:')
    for folder in 'Screenshots', 'Videos', 'files':
        for f in sorted((run / folder).rglob('*')):
            if f.is_file():
                print(f'  {f.relative_to(run).as_posix()}  {f.stat().st_size} bytes')
    return report(settings, run, files)


NO_PICTURES = 'There are no pictures, because the PC was locked. The log files were kept. WinUAE may have run slowly.'


def last_look(settings, machine, name):
    """Look at the screen at the end of a test. Return (what is wrong, what is remarkable)."""
    try:
        shot = machine.screenshot('last_screen')
        if dos_screen.is_empty(shot):
            return None, 'The last screen is empty: it has only one colour.'
        wrong, remark = dos_screen.judge(dos_screen.read(shot, dos_screen.fonts(settings.kickstart(name))))
    except winuae.NoPicture:
        return None, NO_PICTURES
    except (Problem, amos_screen.Unreadable) as e:
        return None, f'The last screen could not be read: {e}'
    return wrong, remark


def make_page(settings, run, steps, problem, errors, remark=None):
    """Make results.html in the folder of a run."""
    names = [f.relative_to(run / 'files').as_posix() for f in sorted((run / 'files').rglob('*')) if f.is_file()]
    collected = [name for name in names if name not in errors and is_log(name, settings.collect)]
    others = [name for name in names if name not in errors and name not in collected]
    note = ('The program wrote no error files.' if settings.errors else 'No error files are named in the settings.') + (
        ' The Amiga shows no error either. Look at the screenshots too: a program that hangs is not noticed.')
    about = json.loads((run / 'test.json').read_text())
    about['result'] = 'failed' if problem or errors else 'look' if remark else 'good'
    about['message'] = problem or (f'The program wrote {", ".join(errors)}' if errors else remark or '')
    (run / 'test.json').write_text(json.dumps(about, indent=1))
    if about['test'] == 'edit':
        note = 'Your program wrote these files in the AMOS editor.'
    return results_page.make(run, steps, problem, errors, collected, others, note, remark)


def editor_page(settings, run, errors, steps=(), problem=None):
    """The page with what the program did in the AMOS editor."""
    (run / 'test.json').write_text(json.dumps({'test': 'edit', 'machine': settings.compile['machine'],
                                               'program': 'your source in the AMOS editor'}, indent=1))
    print(f'Report: {make_page(settings, run, steps, problem, errors)}')


def stop_playing(settings):
    """Stop the machine of "start" and collect everything. It may have been closed by hand already."""
    machine, wrong, remark = Machine.load(settings.running), None, None
    if machine.alive():
        with contextlib.suppress(WinuaeError):
            wrong, remark = last_look(settings, machine, json.loads((machine.folder / 'test.json').read_text())['machine'])
    if remark and 'ended before' in remark:
        remark = 'The program had ended.'
    if json.loads((machine.folder / 'test.json').read_text())['test'] != 'live':
        remark = remark or 'The test was broken off before the end.'
    errors = stop_test(settings, machine)
    page = make_page(settings, machine.folder, [], wrong, errors, remark)
    print(f'Report: {page}')
    if wrong or errors:
        raise Problem(f'FAILED: {wrong or "the program wrote " + ", ".join(errors)}')


def run_once(settings, name, program, machine, floppy, bench):
    """Do a test one time, on one machine. Return its result for the table: folder, page and what was wrong."""
    steps, problem, remark = settings.tests[name].get('steps', []), None, None
    running = start_test(settings, name, program, machine, floppy, bench=bench)
    try:
        do_steps(settings, running, steps, Camera(settings.tests[name]))
        problem, remark = last_look(settings, running, machine)
        if running.missed:
            remark = 'Pictures are missing, because the PC was locked.' if remark != NO_PICTURES else remark
    except WinuaeError as e:
        problem = str(e)
    finally:
        errors = stop_test(settings, running)
    problem = not_started(running.folder, bench) or problem
    page = make_page(settings, running.folder, steps, problem, errors, remark)
    problem = problem or (f'the program wrote {", ".join(errors)}' if errors else None)
    if problem:
        print(f'FAILED: {problem}' + (f'. {remark}' if remark else ''), flush=True)
    elif remark:
        print(f'LOOK: {remark}', flush=True)
    return {'machine': machine, 'folder': running.folder, 'page': page, 'message': problem or remark or '',
            'result': 'failed' if problem else 'look' if remark else 'good'}


def not_started(run, bench):
    """What went wrong with starting the program from Workbench. None if nothing did, or if this was another test."""
    log = run / 'WinUAE' / 'start.log'
    said = log.read_text(encoding='latin-1').strip() if log.exists() else ''
    if not bench or said == 'ready':
        return None
    return said or 'Workbench did not appear, so your program was not started. Did the test wait long enough? Look at the screenshots'


def make_table(settings, name, results):
    """One page for a test on several machines, in a folder of its own."""
    folder = settings.new_run(f'{name}_machines')
    worst = next(r for r in ('failed', 'look', 'good') if any(one['result'] == r for one in results))
    wrong = dict.fromkeys(one['machine'] for one in results if one['result'] == worst != 'good')
    (folder / 'test.json').write_text(json.dumps({
        'test': name, 'machine': ', '.join(dict.fromkeys(one['machine'] for one in results)), 'result': worst,
        'message': f'{"Failed" if worst == "failed" else "Look at"}: {", ".join(wrong)}' if wrong else ''}, indent=1))
    return results_page.make_table(folder, name, worst, results)


def test(settings, name, as_is, machine, repeat=1, keep_going=False, show=False):
    if name not in settings.tests:
        raise Problem(f'there is no test "{name}" in this project. There are: {", ".join(settings.tests)}')
    if repeat < 1:
        raise Problem('--repeat needs a number of 1 or more')
    # Look if everything is right before anything starts.
    check_steps(name, settings.tests[name].get('steps', []))
    Camera(settings.tests[name])
    check_length(settings, name)
    machines = [machine] if machine else settings.machines_of(name)
    for one in machines:
        settings.machine(one)
    floppy, bench = settings.floppy(name), settings.workbench(name)
    if bench and not floppy:
        check_workbench(settings, name)
    if floppy and settings.source.stat().st_mtime > floppy.stat().st_mtime:
        print(f'Note: your source is newer than {floppy.name}. Make the floppy again to test the last changes', flush=True)
    if winuae.locked():
        print('WARNING: the PC is locked. There may be no screenshots and no video, and WinUAE may run slowly. '
              'See "Long Tests on an unattended PC" in MANUAL.md', flush=True)
    program, results = None if floppy else program_to_test(settings, as_is), []
    if bench:
        say_icon(settings)
        bench = prepare_workbench(settings, bench)
        check_workbench(settings, name, bench['version'])
        if settings.with_whdload(name):
            check_whdload(settings, name, bench['whdload'])
    for place, one in enumerate(machines, 1):
        if len(machines) > 1:
            print(f'\n=== Hardware profile {place} of {len(machines)}: {one}', flush=True)
        for number in range(1, repeat + 1):
            if repeat > 1:
                print(f'\n=== Run {number} of {repeat}', flush=True)
            try:
                results.append(run_once(settings, name, program, one, floppy, bench))
            except (Problem, WinuaeError, OSError) as e:
                if len(machines) == 1:
                    raise
                print(f'FAILED: {e}', flush=True)  # the other machines still get their turn
                results.append({'machine': one, 'folder': None, 'page': None, 'message': str(e), 'result': 'failed'})
            if results[-1]['result'] == 'failed' and not keep_going:
                break
        mine = [r for r in results if r['machine'] == one]
        if repeat > 1:
            bad = [str(n) for n, r in enumerate(mine, 1) if r['result'] == 'failed']
            print(f'\n{len(mine)} of {repeat} runs done, {len(bad)} failed' + (f': {", ".join(bad)}' if bad else ''))
    failed = [r for r in results if r['result'] == 'failed']
    if len(machines) > 1:
        print()
        for r in results:
            print(f"{r['machine']:<24} {r['result']:<7} {r['message']}")
        page = make_table(settings, name, results)
    else:
        page = (failed or results[-1:])[0]['page']  # the first run that failed, or else the last one
    print(f'Report: {page}')
    if show and settings.test.get('show_results', True):
        os.startfile(page)
    if failed:
        raise Problem(f'Test "{name}" FAILED' + (f' on {", ".join(dict.fromkeys(r["machine"] for r in failed))}' if len(machines) > 1 else ''))
    print(f'Test "{name}" finished' + (', no errors found' if settings.errors else '. Look at the report: no error files '
                                       'are named in the settings'))


# --- The AMOS editor ---------------------------------------------------------------------

class Source:
    """Keeps the source in VS Code and the program in the AMOS editor the same."""

    def __init__(self, settings, tokens, lines, program):
        self.settings, self.tokens, self.program = settings, tokens, program
        self.lines, self.data = lines, program.read_bytes()
        self.amos = amos_text.to_lines(self.data, tokens)

    def bring_back(self):
        """If the program was saved in AMOS, put the changed lines in the source. Return True if it was."""
        try:
            data = self.program.read_bytes()
            if data == self.data or len(data) < 20:
                return False
            time.sleep(0.5)
            if self.program.read_bytes() != data:
                return False                       # AMOS is still writing
            after = amos_text.to_lines(data, self.tokens)
        except (FileNotFoundError, PermissionError, IndexError):
            return False
        except amos_text.Unreadable as e:
            self.data = data
            print(f'NOT brought back: {e}', flush=True)
            return True
        now, form = read_source(self.settings.source)
        self.data = data
        shown = self.settings.shown(self.settings.source)
        try:
            new = amos_text.merge(self.lines, self.amos, after, now)
        except amos_text.Conflict as e:
            other = self.settings.source.with_suffix('.from_amos.asc')
            lines = amos_text.merge(self.lines, self.amos, after, self.lines)
            write_source(other, lines, form)
            print(f'NOT brought back: {e}.\nYour source was not changed. '
                  f'The version from AMOS is in {self.settings.shown(other)}', flush=True)
            return True
        self.lines, self.amos = amos_text.merge(self.lines, self.amos, after, self.lines), after
        if new != now:
            write_source(self.settings.source, new, form)
            print(f'Saved in AMOS, changes are now in {shown}', flush=True)
        else:
            print(f'Saved in AMOS, no changes for {shown}', flush=True)
        return True


def data_after_labels(lines):
    """Put comments between a label and its Data above the label. The editor needs that, the compiler does not."""
    lines, at = list(lines), 0
    while at < len(lines):
        if re.match(r'\s*\w+:\s*$', lines[at]):
            data = at + 1
            while data < len(lines) and re.match(r"\s*('|Rem\b|$)", lines[data], re.I):
                data += 1
            if data > at + 1 and data < len(lines) and re.match(r'\s*Data\b', lines[data], re.I):
                lines[at:data] = [*lines[at + 1:data], lines[at]]
                at = data
        at += 1
    return lines


def for_editor(settings, lines):
    """Give the program more room for variables: in the editor it needs more than when it is compiled.

    Only the copy in AMOS changes. Lines that you do not edit there are never brought back.
    """
    room = settings.compile.get('editor_buffer_kb')
    return [re.sub(r'^(\s*Set Buffer\s+)\d+\s*$', rf'\g<1>{room}', line, flags=re.I) if room else line
            for line in lines]


ENDED = 'End of program', 'Program interrupted'    # what AMOS says when a program has ended without an error


class Editor:
    """The AMOS editor in the compile machine. It looks at the screen instead of guessing how long AMOS needs."""

    def __init__(self, settings, machine):
        self.settings, self.machine, self.last, self.said_good = settings, machine, None, False
        self.message, self.state = None, 'editor'  # a message that still needs its line; what was on the last pictures
        self.seen = []                             # pictures to delete
        self.font = amos_screen.letters(settings.kickstart(settings.compile['machine']))

    def look(self):
        """Read the screen. The picture is thrown away: the start screen of AMOS shows your registration."""
        shot = self.machine.screenshot('look')
        try:
            self.red = amos_screen.red_line(shot)
            return amos_screen.read(shot, self.font)
        finally:
            shot.unlink()

    def wait_for(self, what, fits, seconds=60):
        end = time.time() + seconds
        while True:
            screen = self.look()
            if fits(screen):
                return screen
            if time.time() > end:
                seen = '\n'.join(f'  {text}' for _, text in screen) or '  (nothing that I can read)'
                raise Problem(f'AMOS did not come to this point: {what}. On its screen:\n{seen}')

    def open(self, name, limit):
        """Load a program in the empty editor, so that there is room for more text."""
        about = 'AMOS Professional Version'
        screen = self.wait_for('the editor is open', lambda s: amos_screen.header(s) or amos_screen.has(s, about), limit)
        if amos_screen.has(screen, about):
            self.machine.press('ESC')
            self.wait_for('the start screen is closed', lambda s: not amos_screen.has(s, about))
        question, load = 'not saved. Save?', 'Load an AMOS program'
        self.machine.press('AMIGA_RIGHT', 'L')
        screen = self.wait_for('load a program', lambda s: amos_screen.has(s, question) or amos_screen.has(s, load))
        if amos_screen.has(screen, question):      # AMOS can ask this about its empty project
            self.machine.press('N')
            self.wait_for('load a program', lambda s: amos_screen.has(s, load))
        self.machine.type(name)
        self.machine.press('RETURN')
        self.wait_for('the program is loaded', lambda s: (amos_screen.header(s) or (0, ''))[1] == name, limit)

    def error(self, line, text):
        """Show an error of AMOS in the same form as one of the compiler, so that VS Code can find the line."""
        print(f'{self.settings.shown(self.settings.source)}:{line}: error: {text} (AMOS)', flush=True)
        if 'out of variable space' in text.lower():
            print('Tip: a program can need more memory for variables in the editor. Raise "Set Buffer in the editor (KB)" under '
                  'Settings, Compiler and editor, More options. Your source stays the same.', flush=True)

    def check(self, *keys, pictures=2):
        """Press the keys and look for a message: red in the header (after F1 or F2) or a box at the bottom.

        Show a new error. Return "error", "good" (AMOS said: No errors), "testing", "ended", "editor" or "running".
        """
        try:
            return self.judge(self.take(*keys, pictures=pictures))
        finally:
            self.clean()

    def pictures(self):
        """The pictures that are there now. With their time, because WinUAE uses a name again."""
        found = set()
        for f in self.machine.folder.glob('*.png'):
            with contextlib.suppress(OSError):     # just deleted
                found.add((f.stat().st_mtime_ns, f))
        return found

    def clean(self):
        """Delete the pictures that were looked at. Not while the Amiga takes others: WinUAE uses the names again."""
        while self.seen:
            self.seen.pop().unlink(missing_ok=True)

    def take(self, *keys, pictures=2):
        """Let the Amiga take a few pictures in a row: AMOS shows a message in the header for only 1.4 seconds."""
        before = self.pictures()
        shot = ['Tool:uaecmd SPC_SCREENSHOT 1', 'Tool:uaecmd SPC_SCREENSHOT 0', 'Tool:pause']
        self.machine.job([*sum(winuae.key_lines(*keys), []), *shot * pictures], 60)
        return [f for _, f in sorted(self.pictures() - before)]

    def film(self, pictures, stop):
        """Take pictures all the time, next to the other work, or a message is gone. Not when a program runs: that costs it time."""
        while not stop.is_set():
            try:
                self.clean()
                pictures.put(self.take(pictures=1 if self.state == 'running' else 5))
                stop.wait(3 if self.state == 'running' else 0.15)     # "only_one" looks each 0.1 second: a compile gets its turn
            except (WinuaeError, OSError):
                stop.wait(0.2)

    def judge(self, shots):
        """Look at pictures. They are deleted later. Returns the same as check."""
        try:
            self.state = self.what_is_on(shots)
            return self.state
        finally:
            self.seen.extend(shots)

    def what_is_on(self, shots):
        time.sleep(0.3)                            # the last picture has to be complete
        if not shots:
            raise WinuaeError('WinUAE did not make a screenshot' + (': the PC is locked' if winuae.locked() else ''))
        shots = [f for f in shots if f.exists()]   # one that was not complete yet can be in two series
        if not shots:
            return self.state
        red = [f for f in shots if amos_screen.red_line(f)]
        messages = [next((words.rstrip('.') for colour, words in amos_screen.read(f, self.font, hidden=True)
                          if colour == 'white'), 'an error that I cannot read') for f in red[-1:]]
        screen = amos_screen.read(shots[-1], self.font)
        found = amos_screen.run_error(shots[-1], self.font, screen)
        said, self.said_good = self.said_good, False
        for text in messages:
            if amos_screen.same(text, 'No errors'):
                self.last = self.message = None
                if not said:                       # the page and VS Code then forget the last error
                    print('AMOS: no errors', flush=True)
                self.said_good = True
                return 'good'
            if amos_screen.same(text, 'Testing'):
                return 'testing'
            if text not in ('Not done', 'Not found'):   # those are about the editor, not about the program
                self.message = text
        if self.message:                           # when the message is gone, the header has the line number again
            place = amos_screen.header(screen)
            if not place:
                return 'testing'
            found, self.message = (place[0], self.message), None
        ended = found and found[1] in ENDED        # AMOS tested it before it ran
        if found and found != self.last:
            print('AMOS: no errors. The program has ended', flush=True) if ended else self.error(*found)
        self.last = found
        return 'ended' if ended else 'error' if found else 'editor' if amos_screen.header(screen) else 'running'

    def validate(self, limit):
        """Press F2 (Test) and wait for the answer of AMOS. Return True if there was an error."""
        print('AMOS tests the program (F2) ...', flush=True)
        state, end = self.check('F2', pictures=8), time.time() + limit
        while state not in ('error', 'good'):
            if time.time() > end:
                raise Problem(f'AMOS gave no answer to F2 in {limit} seconds')
            state = self.check(pictures=8)
        return state == 'error'

    def run(self, limit):
        """Press F1 (Run). AMOS tests the program first, and shows its header until the program starts.

        Return True if the program runs, and False if there was an error.
        """
        state, end = self.check('F1', pictures=8), time.time() + limit
        while state in ('testing', 'editor', 'good') and time.time() < end:
            state = self.check(pictures=8)
        if state in ('testing', 'editor', 'good'):
            raise Problem(f'the program did not start in {limit} seconds, or it was over at once')
        return state == 'running'


def edit(settings, run_it, steps, check_it=False):
    for step in steps:
        winuae.parse(step)
    # Only the copy for AMOS is changed. These changes never come back into the source.
    lines, wrong = data_after_labels(read_source(settings.source)[0]), []
    machine = compile_machine(settings)
    tool, amos, limit = machine.folder / 'tool', settings.compile['amos'], settings.compile.get('timeout', 180)
    if (tool / 'editor').exists() and not (tool / 'closed').exists():
        raise Problem('the AMOS editor is already open: quit AMOS first, or use  amiga.py close')
    print('Opening the AMOS editor ...', flush=True)
    if not (steps or check_it) and settings.compile.get('show_keys', True):
        keys_message.start(os.getpid())            # only when a person is going to edit
    run_job(settings, machine, [
        'C:MakeDir Tool:amos',
        f'C:Copy {amos}/APSystem/#?.Lib Tool:amos QUIET',
        # The configuration is in S: or with the libraries.
        *[line for place in (f'{amos}/APSystem/', 'S:') for line in (
            f'If EXISTS {place}AMOSPro_Interpreter_Config',
            f'C:Copy {place}AMOSPro_Interpreter_Config Tool:amos QUIET', 'EndIf')],
        # Without TEMP the result goes to another place. The last slash is needed.
        compiler(settings, 'token.log', 'FROM program.asc TOKEN TEMP=Tool:work/')],
        {'program.asc': for_amiga(for_editor(settings, lines))})
    fail_on_error(settings, tool / 'token.log', tool / 'work' / 'program.AMOS', lines)
    # The editor has its own drawer, with the files that the program needs when it runs there.
    place = tool / 'edit'
    shutil.rmtree(place, ignore_errors=True)
    shutil.copytree(settings.drawer, place)
    shutil.copyfile(tool / 'work' / 'program.AMOS', place / 'program.AMOS')
    (tool / 'closed').unlink(missing_ok=True)
    (machine.folder / 'collected').unlink(missing_ok=True)
    source = Source(settings, amos_text.load_tokens(tool / 'amos'), lines, place / 'program.AMOS')
    logs = EditorLogs(settings, place)
    # AMOS starts empty: started with a program it leaves almost no room for more text.
    (tool / 'editor').write_bytes(f'Stack 200000\nCD Tool:edit\n{amos}/AMOSPro\n'
                                  f'Echo >Tool:closed yes\n'.encode('latin-1'))
    editor = Editor(settings, machine)
    # The editor runs next to the script that waits for work, so you can compile while it is open.
    machine.job(['Run >NIL: C:Execute Tool:editor'])
    editor.open('program.AMOS', limit)
    print('The program is open in the AMOS editor.', flush=True)
    if check_it:
        if editor.validate(limit):
            wrong.append('AMOS found an error')
        print(f'Validate FAILED: {" and ".join(wrong)}' if wrong else 'Validate: AMOS found no errors', flush=True)
    if run_it:
        if editor.run(limit):
            print('The program runs in AMOS.', flush=True)
        else:
            print('The program did not start or stopped at once.', flush=True)
            wrong.append('AMOS found an error')
    if steps and run_it and wrong:                 # the keys are for the program, not for the editor
        close_compile_machine(settings, own=True)
        raise Problem(f'FAILED: {" and ".join(wrong)}')
    if steps:
        results, errors = settings.new_run('edit'), []
        try:
            do_steps(settings, machine, steps)
            source.bring_back()
            if run_it and editor.check() == 'error':
                wrong.append('the program stopped with an error in AMOS')
        finally:
            for f in [*machine.folder.glob('*.png'), *(machine.folder / 'Videos').glob('*')]:
                place = results / ('Screenshots' if f.suffix == '.png' else 'Videos')
                place.mkdir(exist_ok=True)
                shutil.copyfile(f, place / f.name)
                print(f'  {place / f.name}')
            errors = report(settings, results, logs.keep(results)[0])
            close_compile_machine(settings, own=True)
            editor_page(settings, results, errors, steps, ' and '.join(wrong) or None)
        if errors:
            wrong.append(f'the program wrote {", ".join(errors)}')
        if wrong:
            raise Problem(f'FAILED: {" and ".join(wrong)}')
        return
    print('Save with Amiga + S to send your changes back. Quit AMOS when you are done.', flush=True)
    pictures, stop = queue.SimpleQueue(), threading.Event()
    camera = threading.Thread(target=editor.film, args=(pictures, stop), daemon=True)
    camera.start()
    while machine.alive() and not (tool / 'closed').exists():
        source.bring_back()
        logs.look()
        with contextlib.suppress(queue.Empty, Problem, WinuaeError, OSError, amos_screen.Unreadable):
            editor.judge(pictures.get(timeout=0.2))
    stop.set()
    camera.join(15)
    with contextlib.suppress(OSError):
        editor.clean()
    try:
        source.bring_back()
        logs.look()
        files, run = logs.keep()
    finally:
        with contextlib.suppress(OSError):         # "close" waits for this before it deletes the folder
            (machine.folder / 'collected').write_text('yes')
    if files:
        print(f"The log files are in {run / 'files'}")
        editor_page(settings, run, [name for name in sorted(files) if is_log(name, settings.errors)])


def indent(settings):
    """Indent the source. Only the spaces in front of the lines change."""
    lines, form = read_source(settings.source)
    shown = settings.shown(settings.source)
    try:
        new = amos_indent.indent(lines, settings.indent.get('spaces', 3), settings.indent.get('subroutines', False))
    except amos_indent.Unbalanced as e:
        raise Problem(f'{shown}:{e.args[0]}: error: {e.args[1]}. Nothing was changed')
    changed = sum(a != b for a, b in zip(lines, new))
    if changed:
        write_source(settings.source, new, form)
    print(f'{shown}: {changed} of {len(lines)} lines got other spaces in front' if changed else f'{shown}: the indentation was right already')


# --- VS Code -----------------------------------------------------------------------------

def add_to_vscode(settings):
    """Put the menu entries in the project, with the place where this script is now."""
    this, guide = str(HERE / 'amiga.py'), HERE / 'MANUAL.md'

    def task(label, *arguments, **more):
        return {'label': label, 'type': 'process', 'command': sys.executable, 'args': [this, *arguments],
                'problemMatcher': [], **more}

    errors = {'owner': 'amos', 'fileLocation': ['relative', '${workspaceFolder}'],
              'pattern': {'regexp': r'^(.+):(\d+): (error): (.+)$', 'file': 1, 'line': 2, 'severity': 3, 'message': 4}}
    tasks = {'version': '2.0.0', 'tasks': [
        task('Amiga: compile', 'build', group={'kind': 'build', 'isDefault': True}, problemMatcher=errors),
        task('Amiga: test', 'test', '${input:test}', '--show', group={'kind': 'test', 'isDefault': True}),
        task('Amiga: test many times', 'test', '${input:test}', '--repeat', '${input:times}', '--show'),
        task('Amiga: open in AMOS', 'edit', problemMatcher=errors),
        task('Amiga: validate in AMOS', 'edit', '--validate', problemMatcher=errors),
        task('Amiga: run in AMOS', 'edit', '--run', problemMatcher=errors),
        task('Amiga: fix indentation', 'indent', problemMatcher=errors),
        task('Amiga: close the WinUAE of the compiler', 'close'),
        task('Amiga: control page', 'page', isBackground=True, presentation={'reveal': 'silent'})],
        'inputs': [{'id': 'times', 'type': 'promptString', 'default': '10',
                    'description': 'How many times? It stops at the first error.'},
                   {'id': 'test', 'type': 'pickString', 'description': 'Which test?', 'options': list(settings.tests)}]}
    file = settings.folder / '.vscode' / 'tasks.json'
    if file.exists():                              # keep your own tasks
        try:
            old = json.loads(file.read_text(encoding='utf-8-sig'))
        except json.JSONDecodeError:
            raise Problem(f'{file} was not changed: it has comments or errors in it. Remove those first')
        tasks['tasks'] += [t for t in old.get('tasks', []) if not str(t.get('label')).startswith('Amiga: ')]
        tasks['inputs'] += [i for i in old.get('inputs', []) if i.get('id') not in ('test', 'times')]
    file.parent.mkdir(exist_ok=True)
    file.write_text(json.dumps(tasks, indent=2) + '\n', encoding='utf-8')
    print(f'Made {file}\n\nFor an AI assistant in VS Code, put this in its instructions file '
          f'(such as CLAUDE.md or .github\\copilot-instructions.md):\n\n'
          f'Compile and test on the Amiga with: "{sys.executable}" "{this}"\n'
          f'Read "{guide}" first.')


def make_extension(install):
    """Make the extension for VS Code. It is a ZIP with a fixed layout, and it knows where this folder is."""
    source, file = HERE / 'vscode_extension', HERE / 'out' / 'amos-winuae.vsix'
    about = json.loads((source / 'package.json').read_text(encoding='utf-8'))
    file.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(file, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<?xml version="1.0" encoding="utf-8"?><Types xmlns="http://schemas.'
                   'openxmlformats.org/package/2006/content-types"><Default Extension="json" ContentType="application/json"/>'
                   '<Default Extension="js" ContentType="application/javascript"/>'
                   '<Default Extension="vsixmanifest" ContentType="text/xml"/></Types>')
        z.writestr('extension.vsixmanifest', f'''<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
<Metadata><Identity Language="en-US" Id="{about['name']}" Version="{about['version']}" Publisher="{about['publisher']}"/>
<DisplayName>{about['displayName']}</DisplayName><Description xml:space="preserve">{about['description']}</Description>
<Properties><Property Id="Microsoft.VisualStudio.Code.Engine" Value="{about['engines']['vscode']}"/>
<Property Id="Microsoft.VisualStudio.Code.ExtensionKind" Value="ui"/></Properties></Metadata>
<Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation><Dependencies/>
<Assets><Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/></Assets>
</PackageManifest>''')
        for name in 'package.json', 'extension.js':
            z.write(source / name, f'extension/{name}')
        z.writestr('extension/place.json', json.dumps({'folder': str(HERE), 'python': sys.executable}))
    print(f'Made {file}')
    if install:
        code = shutil.which('code')
        if not code:
            raise Problem('VS Code was not found. In VS Code: Extensions, "...", Install from VSIX')
        if subprocess.run([code, '--install-extension', str(file), '--force']).returncode:
            raise Problem('VS Code did not install the extension')


# --- The commands ------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--project', metavar='FOLDER')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('page').add_argument('--no-browser', action='store_true')
    commands.add_parser('check')
    commands.add_parser('build').add_argument('--install', action='store_true')
    commands.add_parser('disk').add_argument('--card', action='store_true')
    commands.add_parser('release').add_argument('kind', choices=['lha', 'adf', 'whdload'])
    command = commands.add_parser('test')
    command.add_argument('name')
    command.add_argument('--repeat', type=int, default=1)
    command.add_argument('--keep-going', action='store_true')
    command.add_argument('--show', action='store_true')
    start = commands.add_parser('start')
    start.add_argument('--record', action='store_true')
    start.add_argument('--front', action='store_true')
    for command in command, start:
        command.add_argument('--as-is', action='store_true')
        command.add_argument('--machine')
    commands.add_parser('send').add_argument('steps', nargs='+')
    commands.add_parser('stop')
    commands.add_parser('close').add_argument('--unused', action='store_true')
    commands.add_parser('vscode')
    commands.add_parser('extension').add_argument('--install', action='store_true')
    commands.add_parser('indent')
    commands.add_parser('update')
    command = commands.add_parser('edit')
    how = command.add_mutually_exclusive_group()
    how.add_argument('--run', action='store_true')
    how.add_argument('--validate', action='store_true')
    command.add_argument('--steps', nargs='+', default=[])
    choice = parser.parse_args()
    if sys.stdout is None:                         # started by "Control page.cmd", without a console
        sys.stdout = sys.stderr = open(os.devnull, 'w')
    sys.stdout.reconfigure(errors='replace')
    try:
        if choice.command == 'page':
            import control_page                    # only here: the other commands do not need it
            return control_page.serve(projects.choose(choice.project, last=True), checked, Settings, not choice.no_browser)
        if choice.command == 'extension':
            return make_extension(choice.install)
        if choice.command == 'update':
            return update.update()
        settings = Settings(projects.choose(choice.project))
        projects.prepare(settings.folder)
        projects.remember(settings.folder)
        if choice.command == 'check':
            check(settings)
        elif choice.command == 'build':
            build(settings, choice.install)
        elif choice.command == 'disk':
            make_disk(settings, choice.card)
        elif choice.command == 'release':
            release(settings, choice.kind)
        elif choice.command == 'test':
            test(settings, choice.name, choice.as_is, choice.machine, choice.repeat, choice.keep_going,
                 choice.show)
        elif choice.command == 'start':
            chosen = choice.machine or settings.run_machine()
            machine = start_test(settings, 'live', program_to_test(settings, choice.as_is), chosen, playing=choice.front)
            settings.chosen.parent.mkdir(parents=True, exist_ok=True)
            settings.chosen.write_text(chosen, encoding='utf-8')     # the next Run starts with this one
            if choice.front:
                if not (machine.to_front() and machine.wake_sound()):
                    print('Click in the WinUAE window to play. No sound? Click on another window and then in WinUAE again.')
            if choice.record:
                machine.video(True)
                machine.save(settings.running)
            print(f'When you stop it, the report comes in {machine.folder}')
        elif choice.command == 'send':
            machine = Machine.load(settings.running)
            do_steps(settings, machine, choice.steps)
        elif choice.command == 'stop':
            stop_playing(settings)
        elif choice.command == 'close' and choice.unused:
            close_when_ready(settings)
        elif choice.command == 'close':
            close_compile_machine(settings)
            print('The WinUAE of the compiler is closed')
        elif choice.command == 'vscode':
            add_to_vscode(settings)
        elif choice.command == 'indent':
            indent(settings)
        elif choice.command == 'edit':
            try:
                edit(settings, choice.run, choice.steps, choice.validate)
            finally:
                close_when_ready(settings)
    except (Problem, WinuaeError, projects.NoProject, update.NoUpdate, amos_text.Unreadable, amos_screen.Unreadable) as e:
        sys.exit(str(e))
    except KeyboardInterrupt:
        sys.exit('Stopped')


if __name__ == '__main__':
    main()
