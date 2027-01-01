"""Looks for a newer version of the toolchain on GitHub, and puts it in place of this one.

It only asks for the list of releases, and sends nothing about this PC or its projects. The settings and the
projects are never touched: a release does not have them. The old files go to out\\before_update first.
"""
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import tomllib
import urllib.request
import zipfile
from pathlib import Path

import projects

HERE = projects.HERE
RELEASES = 'https://api.github.com/repos/rikponne/vscode-winuae-amospro_toolchain/releases'
PAGE = 'https://github.com/rikponne/vscode-winuae-amospro_toolchain'
DOWNLOAD = 'https://github.com/rikponne/vscode-winuae-amospro_toolchain/archive/refs/tags/'
FOUND = HERE / 'out' / 'update.json'               # what GitHub said last, and when to ask again
ABOUT = 'vscode_extension/package.json'            # has the version of the whole toolchain
VERSION = json.loads((HERE / ABOUT).read_text(encoding='utf-8'))['version']
TITLE = 'Update the toolchain'
QUIET = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
MOST = 100 << 20                                   # larger than this is not a release of the toolchain
looking = threading.Lock()


class NoUpdate(Exception):
    """Why there is no update. Nothing was changed then."""


def number(version):
    """'v0.10.0' becomes (0, 10, 0), to compare. None for a name that is not a version."""
    found = re.fullmatch(r'v?(\d+)\.(\d+)\.(\d+)', str(version))
    return tuple(map(int, found.groups())) if found else None


# --- Looking -----------------------------------------------------------------------------

def get(address):
    with urllib.request.urlopen(address, timeout=20) as answer:
        data = answer.read(MOST + 1)
    if len(data) > MOST:
        raise OSError('the answer is too large')
    return data


def look():
    """Ask GitHub for the newest release, and remember the answer. None if there is nothing newer."""
    newer = [one for one in json.loads(get(RELEASES)) if not one['draft'] and (number(one['tag_name']) or ()) > number(VERSION)]
    newer.sort(key=lambda one: number(one['tag_name']), reverse=True)
    found = {'version': newer[0]['tag_name'].removeprefix('v'), 'tag': newer[0]['tag_name'], 'notes': '\n\n'.join(
        f"{one['tag_name'].removeprefix('v')}\n{(one['body'] or '').strip()}" for one in newer)} if newer else None
    remember(found, 24)
    return found


def remember(found, hours):
    FOUND.parent.mkdir(exist_ok=True)
    FOUND.write_text(json.dumps({'found': found, 'again': time.time() + hours * 3600}), encoding='utf-8')


def wanted():
    """Whether this PC may ask GitHub. Not before there are settings, so that somebody can switch it off first."""
    try:
        return tomllib.loads(projects.PC.read_text(encoding='utf-8-sig')).get('toolchain', {}).get('look_for_updates', True)
    except (OSError, ValueError, AttributeError):
        return False


def known():
    """The newer version that was found, for the page. Once a day it asks again, without letting the page wait."""
    try:
        now = json.loads(FOUND.read_text(encoding='utf-8'))
        found, again = now['found'], now['again']
    except (OSError, ValueError, KeyError, TypeError):
        found, again = None, 0
    if not 0 < again - time.time() < 90000 and wanted() and looking.acquire(blocking=False):
        threading.Thread(target=look_quietly, args=(found,), daemon=True).start()
    return found if found and (number(found['version']) or ()) > number(VERSION) else None


def check():
    """The button "Check for updates": ask now, also when the daily check is off."""
    with looking:
        try:
            found = look()
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise NoUpdate(f'GitHub did not answer: {e}')
    return {'version': found and found['version']}


def look_quietly(found):
    try:
        look()
    except Exception:                              # no internet, or GitHub says no: that is nobody's problem
        remember(found, 1)
    finally:
        looking.release()


# --- Updating ----------------------------------------------------------------------------

def update():
    """Put the newest version in place of this one."""
    print('Looking on GitHub ...', flush=True)
    try:
        found = look()
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise NoUpdate(f'GitHub did not answer: {e}. Nothing was changed')
    if not found:
        return print(f'This is the newest version: {VERSION}')
    if what := busy():
        raise NoUpdate(f'{what} is still busy. Wait until it is ready, and try again. Nothing was changed')
    place = HERE / 'out' / 'update'
    shutil.rmtree(place, ignore_errors=True)
    try:
        if (HERE / '.git').exists():
            with_git(place)
        else:
            print(f"Downloading {found['version']} ...", flush=True)
            try:
                data = get(DOWNLOAD + found['tag'] + '.zip')
            except OSError as e:
                raise NoUpdate(f'the download failed: {e}. Nothing was changed')
            fresh, version = unpack(data, place)
            if version != found['version']:
                raise NoUpdate(f"the download is version {version} and not {found['version']}. Nothing was changed")
            try_out(fresh)
            replace(fresh)
    finally:
        shutil.rmtree(place, ignore_errors=True)
    print(f"The toolchain is now version {found['version']}. The settings and projects are the same as before.", flush=True)
    extension()
    print('A control page that is open renews itself in a few seconds.')


def busy():
    """What a control page is doing now, in any project."""
    updates = 0
    for note in (HERE / 'out' / 'pages').glob('*'):
        try:
            state = json.loads(urllib.request.urlopen(note.read_text() + 'state', timeout=10).read())
        except (OSError, ValueError):              # this page was not closed in the normal way
            continue
        for job in state['jobs'].values():
            updates += job['code'] is None and job['title'] == TITLE
            if job['code'] is None and (job['title'] != TITLE or updates > 1):     # one of them is this update itself
                return f"\"{job['title']}\" in {state['project']}"
        if state['playing']:
            return f"The Run in {state['project']}"
    return None


def unpack(data, place):
    """Unpack a version in its own folder. Return the folder with amiga.py, and the version."""
    place.mkdir(parents=True)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(one.file_size for one in z.infolist()) > MOST:
                raise NoUpdate('the download is too large. Nothing was changed')
            z.extractall(place)                    # Python keeps all names inside this folder
        fresh = next(f.parent for f in (*place.glob('amiga.py'), *place.glob('*/amiga.py')))
        return fresh, json.loads((fresh / ABOUT).read_text(encoding='utf-8'))['version']
    except (zipfile.BadZipFile, StopIteration, OSError, ValueError, KeyError) as e:
        raise NoUpdate(f'the download is not complete ({type(e).__name__}). Nothing was changed')


def try_out(fresh):
    """Start the new version before it takes the place of this one: it can need a newer Python, or another package."""
    print('Checking if it works on this PC ...', flush=True)
    done = subprocess.run([sys.executable, '-B', '-c', 'import amiga, control_page'], cwd=fresh, capture_output=True,
                          stdin=subprocess.DEVNULL, creationflags=QUIET)
    if done.returncode:
        words = done.stderr.decode('utf-8', 'replace').strip().splitlines()
        raise NoUpdate(f"the new version does not start on this PC: {words[-1] if words else 'no message'}. Nothing was changed. "
                       'Its README says which Python and packages it needs')


def replace(fresh):
    """Copy the new files over the old ones. If one cannot be written, all old files come back."""
    files = [f.relative_to(fresh) for f in fresh.rglob('*') if f.is_file()]
    files = [f for f in files if not f.name.startswith('settings.toml') and f.parts[0] not in ('out', '.git')]
    old = HERE / 'out' / 'before_update' / VERSION
    shutil.rmtree(old, ignore_errors=True)
    done = []
    try:
        for name in files:                         # first a copy of everything, then the new files
            (old / name).parent.mkdir(parents=True, exist_ok=True)
            if (HERE / name).exists():
                shutil.copy2(HERE / name, old / name)
        for name in files:
            (HERE / name).parent.mkdir(parents=True, exist_ok=True)
            new = HERE / (str(name) + '.new')
            shutil.copyfile(fresh / name, new)
            done.append(name)
            new.replace(HERE / name)
    except OSError as e:
        for name in done:
            (HERE / (str(name) + '.new')).unlink(missing_ok=True)
            if (old / name).exists():
                shutil.copy2(old / name, HERE / name)
            else:
                (HERE / name).unlink(missing_ok=True)
        raise NoUpdate(f'a file cannot be replaced: {e}. The old version is back')
    print(f'The old version is kept in {old}', flush=True)


def git(*words):
    try:
        done = subprocess.run(['git', '-C', str(HERE), *words], capture_output=True, stdin=subprocess.DEVNULL, creationflags=QUIET)
    except FileNotFoundError:
        raise NoUpdate('this folder was made with Git, but Git was not found on this PC. Nothing was changed')
    if done.returncode:
        raise NoUpdate(f"Git says: {done.stderr.decode('utf-8', 'replace').strip()}. Nothing was changed")
    return done.stdout


def with_git(place):
    """This folder is a clone: let Git do it, so that it stays one."""
    print('This folder was made with Git, so Git gets the new version ...', flush=True)
    if changed := git('status', '--porcelain', '--untracked-files=no').decode('utf-8', 'replace').split('\n')[:-1]:
        raise NoUpdate(f"these files of the toolchain were changed on this PC: {', '.join(line[3:] for line in changed)}. "
                       'Commit or undo that first. Nothing was changed')
    before = git('rev-parse', '--short', 'HEAD').decode().strip()
    git('fetch')
    fresh, version = unpack(git('archive', '--format=zip', '@{upstream}'), place)
    if (number(version) or ()) <= number(VERSION):
        raise NoUpdate('the branch of this clone does not have the new version yet. Nothing was changed')
    try_out(fresh)
    git('merge', '--ff-only', '@{upstream}')
    print(f'The old version is commit {before}', flush=True)


def extension():
    """Renew the extension as well, if VS Code has it."""
    code = shutil.which('code')
    if not code:
        return
    has = subprocess.run([code, '--list-extensions'], capture_output=True, stdin=subprocess.DEVNULL, creationflags=QUIET).stdout
    if b'amos-winuae.amos-winuae' not in has.lower():
        return
    done = subprocess.run([sys.executable, str(HERE / 'amiga.py'), 'extension', '--install'], capture_output=True,
                          stdin=subprocess.DEVNULL, creationflags=QUIET)
    print('The extension is renewed too. Click "Restart Extensions" if VS Code asks for it, or restart VS Code.' if not done.returncode else
          'The extension could not be renewed. Do it by hand:  python amiga.py extension --install', flush=True)


# --- A control page that is open ---------------------------------------------------------

def stamp():
    """Changes when a file of the toolchain changes."""
    files = [HERE / 'amiga.py', HERE / ABOUT, *(f for f in Path(__file__).parent.iterdir() if f.is_file())]
    try:
        return hashlib.sha256(repr([(f.name, f.stat().st_mtime_ns, f.stat().st_size) for f in sorted(files)]).encode()).hexdigest()[:16]
    except OSError:                                # just being replaced
        return ''
