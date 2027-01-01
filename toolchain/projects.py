"""Where the settings are: one file for this PC, next to this script, and one in the folder of each project.

Everything that belongs to a project and is only for this PC is in its folder "local", which Git ignores.
"""
import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # the folder with amiga.py
PC = HERE / 'settings.toml'
LIST = HERE / 'settings.toml.projects'             # the projects that were used, the last one first; Git ignores it


class NoProject(Exception):
    pass


def file_of(folder):
    return Path(folder) / 'local' / 'project_settings.toml'


def find(start):
    """The project that a folder is in: this folder or one above it. None if there is no project."""
    start = Path(start).resolve()
    return next((folder for folder in (start, *start.parents) if file_of(folder).is_file()), None)


def known():
    """The projects that were used before and are still there."""
    try:
        folders = [Path(line) for line in LIST.read_text(encoding='utf-8').splitlines() if line.strip()]
    except OSError:
        return []
    return [folder for folder in folders if file_of(folder).is_file()]


def remember(folder):
    folders = known()
    if folders[:1] != [folder]:
        LIST.write_text(''.join(f'{one}\n' for one in [folder, *(f for f in folders if f != folder)]), encoding='utf-8')


def prepare(folder):
    """Make the folder "local" of a project. It tells Git by itself to ignore everything in it."""
    place = file_of(folder).parent
    place.mkdir(exist_ok=True)
    if not (place / '.gitignore').exists():
        (place / '.gitignore').write_text('# Only for this PC. Git ignores everything in this folder.\n*\n', encoding='utf-8')


def choose(given, last=False):
    """The project for a command: the given folder, the one that you are in, or the only one. With last: the last one."""
    if given:
        folder = Path(given).resolve()
        if not folder.is_dir():
            raise NoProject(f'there is no folder {folder}')
        return find(folder) or folder
    folder, others = find(Path.cwd()), known()
    if folder:
        return folder
    if others and (last or len(others) == 1):
        return others[0]
    if last:
        return None
    raise NoProject('which project? Go to its folder first, or use  amiga.py --project FOLDER ...' + (
        ' You used:\n' + '\n'.join(map(str, others)) if others else ' Its settings are made with  amiga.py page'))


def note_of(folder):
    """The file with the address of the control page of a project, as long as that page is open."""
    return HERE / 'out' / 'pages' / hashlib.sha256(str(folder or '').lower().encode()).hexdigest()[:16]
