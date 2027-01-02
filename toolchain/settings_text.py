"""The settings: what there is to choose, and changing the two files with settings without losing anything else in them.

settings.toml is for this PC, project_settings.toml for one project. You can still edit them by hand. Only the
values that you change are replaced, so comments and everything else in the files stay.
"""
import json
import re
import tomllib

import update

# What belongs to this PC and not to the project. None: the whole section.
ON_PC = {'winuae': None, 'toolchain': None, 'compile': ('machine', 'disk', 'amos', 'system', 'extra', 'keep_open', 'show_keys', 'timeout'),
         'test': ('silent', 'minimized', 'show_results')}
# Per page: section, key, label, kind, value when it is not in the file, explanation.
# A text alone is a heading, and ('text', ...) is a paragraph.
MORE = 'More options'                              # what comes below this, up to the next heading, is closed at first
ALL, MINE = 'For all projects', 'This project'
PAGES = {
    'Paths': [
        ALL,
        ('text', 'The toolchain works on a copy; your own disk or folder is never changed.'),
        ('winuae', 'program', 'WinUAE program', 'file', '', 'The program winuae64.exe.'),
        ('compile', 'disk', 'Workbench and AMOS disk', 'file or folder', '',
         'The hard disk file, or the folder, with Workbench and AMOS Professional.'),
        ('compile', 'system', 'Its Amiga name', 'text', 'DH1:',
         'Only change this if the disk file has its own partition table (RDB): then fill in the name of the partition with Workbench.'),
        ('compile', 'amos', 'AMOS path on that disk', 'text', '', 'An Amiga path, such as SYS:Programs/AMOS_Pro'),
        MINE,
        ('text', 'Places inside this folder are saved without the first part, so the project also works on another PC.'),
        ('project', 'source', 'Source', 'file', '', 'Your program as text (.asc).'),
        ('project', 'drawer', 'Program drawer', 'folder', '',
         'The drawer with your program and everything that it loads: pictures, music, data and icons. It is what a user of your '
         'program gets. The compiled program is added on a copy, so nothing changes here.'),
        ('project', 'program', 'Program name', 'text', '', 'The file name that your program gets in that drawer. For example MyGame'),
        ('project', 'output', 'Output folder', 'folder', 'local\\out',
         'Everything that the toolchain makes comes here, in four folders: compiled_program, hd_images, release and results.'),
        MORE,
        ('project', 'floppy_drawer', 'Program drawer for floppy', 'folder', '',
         'Only if the floppy image needs other files than a hard disk, such as packed ones. The newest program is added here too. '
         'Empty: the same program drawer.'),
        ('project', 'extra_files', 'Extra files for the disk', 'folder', '',
         'Only if your program needs more than its own drawer to start: an own S\\Startup-Sequence, commands in C, or libraries in Libs. '
         'What is in this folder comes at the top of every hard disk image and floppy image. Empty: the toolchain makes a '
         'Startup-Sequence that starts your program.'),
        ('project', 'disk_images', 'Other folder for hard disk images', 'folder', '',
         'Only if you want the images of "Make hard disk image" in another place. Empty: hd_images in the output folder.')],
    'Hardware profiles': [
        ('winuae', 'profiles', 'Hardware profiles', 'profiles', [], ''),
        ('winuae', 'instead', 'Used instead', 'instead', [], '')],
    'Compiler and editor': [
        ALL,
        ('compile', 'machine', 'Hardware profile to compile and edit on', 'profile', '', 'Choose a fast one with a lot of memory.'),
        ('compile', 'keep_open', 'Keep WinUAE open after compiling or editing', 'yes', False,
         'The next compile then starts a few seconds sooner, because the Amiga is already on. Without this, WinUAE closes when the work is done.'),
        ('compile', 'show_keys', 'Show the keys when AMOS opens', 'yes', True, 'A small Windows message with the keys to save and to check for errors.'),
        MORE,
        ('compile', 'timeout', 'Give up after (seconds)', 'number', 180,
         'If compiling takes longer than this, the toolchain stops waiting and tells you.'),
        MINE,
        ('indent', 'spaces', 'Fix indentation: spaces for each level', 'number', 3, 'AMOS uses 3.'),
        ('indent', 'subroutines', 'Fix indentation: also subroutines', 'yes', False,
         'Goes further than AMOS: the lines between a label and its Return go one level deeper. Leave it off for exactly the style of AMOS.'),
        MORE,
        ('compile', 'options', 'Compiler options', 'text', '', 'Extra words for the AMOS compiler (APCmp).'),
        ('compile', 'editor_buffer_kb', 'Set Buffer in the editor (KB)', 'number', None,
         'Only needed if AMOS reports "Out of variable space" when your program runs in the editor. A program can need a larger '
         'Set Buffer there than when it is compiled. This setting raises it only in the copy that opens in AMOS. Your source stays '
         'the same, so the compiled program keeps using less memory. Recommended first try: 64. Empty: as in your source.')],
    'Run and Tests': [
        ALL,
        ('test', 'silent', 'No sound during Tests', 'yes', True,
         'For every hardware profile. A video still gets the sound. If you click in the WinUAE window, you do hear it.'),
        ('test', 'minimized', 'Minimize WinUAE during Tests', 'yes', False,
         'WinUAE starts in the taskbar, so its window is not in your way. Screenshots and videos are still made.'),
        ('test', 'show_results', 'Open the report automatically after a Run or a Test', 'yes', True, 'You can always open it later under Results.'),
        MINE,
        ('text', 'Every Test starts WinUAE on each hardware profile you chose for it, follows your steps (scripting), takes the screenshots '
         'and keeps the log files. All except Floppy Tests compile your program first if the source has changed.')],
    'WHDLoad': [
        MINE,
        ('text', 'Only for "Make WHDLoad archive" and WHDLoad Tests. The standard values are good for most programs. '
         'The program always runs on Kickstart 3.1 there: WHDLoad takes the right file for each Amiga by itself.'),
        ('whdload', 'name', 'Name', 'text', '',
         'WHDLoad shows it, and names the drawer with the saved files after it. So give each program its own name, and keep it in new versions. Empty: the program name.'),
        ('whdload', 'about', 'Copyright line', 'text', '', 'WHDLoad shows it when the program starts. For example 2027 Your Name'),
        ('whdload', 'chip_kb', 'Chip RAM for the program (KB)', 'number', 1024, 'A user needs an Amiga with at least this much Chip RAM. The most is 2044.'),
        ('whdload', 'other_kb', 'Other RAM for the program (KB)', 'number', 1024,
         'Next to the Chip RAM, and taken from the Fast RAM of the user. More for a large program. With the standard values a user needs about 4 MB of Fast RAM.')],
    'Log files': [
        MINE,
        ('text', 'Name the log files that your program writes. They are collected after every Run, every Test and every session in the '
         'AMOS editor. The report shows their text. The files themselves are in the output folder (see Paths), under results, in a '
         'folder with the date and time.'),
        ('text', 'One name on each line, without a drawer. * replaces a part of a name, such as *.log. Files in RAM: cannot be collected.'),
        ('logs', 'collect', 'Files to show in the report', 'list', [], ''),
        ('logs', 'errors', 'Files that mean an error', 'list', [],
         'Files that your program only writes when something is wrong. If one is there, the Test has failed.')],
    'Updates': [
        ALL,
        ('text', f'This is version {update.VERSION} of the toolchain.'),
        ('toolchain', 'look_for_updates', 'Look for a newer version once a day', 'yes', True,
         'Asks GitHub for the list of versions. Nothing about your PC or your projects is sent. If there is a newer one, "Update available" appears at the top.')]}
ABOUT = {
    'Hardware profiles': 'Select the WinUAE configurations to use for compiling, running and testing. They are available in all projects. '
                         'To change a configuration, edit and save it in WinUAE.',
    'quick': 'Boots your program directly from a temporary hard disk image. Fast, for everyday use.',
    'workbench': 'Starts your program from a temporary copy of your Workbench, as a user with a hard disk would. Your own Workbench disk is never changed.',
    'whdload': 'Starts the WHDLoad version of your program from a temporary copy of your Workbench. WHDLoad and its Kickstart 3.1 files must be on that Workbench disk.',
    'floppy': 'Boots a copy of your finished floppy image. Nothing is compiled, so make a new floppy image first if your source has changed. '
              'Only for programs on one floppy: changing floppies during a Test is not possible.'}
FLOPPY = ('floppy', 'Floppy image (.adf)', 'file', '', 'With * in the name it takes the newest, such as  local\\out\\release\\*.adf')
WORKBENCH = ('workbench_disk', 'Workbench disk', 'file or folder', '',
             'Choose a hard disk file, or a folder, with Workbench 2.0 or newer that fits the Kickstart of the hardware profile.')
WORKBENCH_HELP = {'own': 'The Test uses a copy of your Workbench and AMOS disk.',      # shown when no other disk is chosen
                  'whdload': 'WHDLoad and its Kickstart 3.1 files must be installed on it.',
                  'time': 'Workbench needs time to start, so let the steps wait longer than in a Quick Test.'}
ONE_TEST = [('machines', 'Run on', 'machines', [], 'Select more than one to test on all of them, one after the other, with one report.'),
            ('steps', 'Steps', 'steps', [], 'One on each line, from top to bottom.'),
            ('screenshots_every', 'Screenshot every (seconds)', 'seconds', None, 'Apart from the steps. Such as 5 or 0.5. Empty: only where the steps say so.'),
            ('video_from', 'Video from (second)', 'seconds', None, 'Counted from when the Amiga is switched on. Empty: no video.'),
            ('video_to', 'Video to (second)', 'seconds', None, 'Empty: until the end of the Test.')]
START = ('start', 'Start from', 'start', '', '')   # "workbench" or "whdload"; the page fills it in


class Wrong(Exception):
    """Something the user can correct."""


# --- The text of a file with settings ----------------------------------------------------

def as_text(value):
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, str):
        plain = "'" not in value and value.isprintable()
        return f"'{value}'" if plain else json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        items = [as_text(v) for v in value]
        line = f"[{', '.join(items)}]"
        return line if len(line) < 100 else '[\n' + ''.join(f'    {i},\n' for i in items) + ']'
    return str(value)


def end_of_value(text, at):
    """Return the place behind a value: at the end of the line or at the spaces before a comment."""
    depth, last = 0, at
    while at < len(text):
        c = text[at]
        if c in '"\'':
            at += 1
            while text[at] != c:
                at += 2 if c == '"' and text[at] == '\\' else 1
        elif c == '#':
            if not depth:
                break
            at = text.index('\n', at)
        elif c == '\n' and not depth:
            break
        depth += (c == '[') - (c == ']')
        at += 1
        if not c.isspace():
            last = at
    return last


def keys_of(text, section):
    """Return the start of a section, the end of its last value, and {key: (start, start of value, end of value)}."""
    header = re.search(rf'^[ \t]*\[{re.escape(section)}\][^\n]*', text, re.M)
    if not header:
        return None
    at, last, keys = header.end(), header.end(), {}
    while found := re.compile(r'\n[ \t]*(?:#[^\n]*|(\[)[^\n]*|([\w-]+)[ \t]*=[ \t]*|(?=\n|$))').match(text, at):
        if found[1]:
            break
        at = found.end()
        if found[2]:
            end = end_of_value(text, at)
            keys[found[2]] = found.start() + 1, at, end
            line_end = text.find('\n', end)
            at = last = len(text) if line_end < 0 else line_end
        elif at == len(text):
            break
    return header.start(), last, keys


def change(text, old, new):
    """Return the text with the differences between two sets of settings, {section: {key: value}}."""
    for section in old:
        if section not in new:
            start, last, _ = keys_of(text, section)
            text = text[:start] + text[last:].lstrip('\n')
    for section, values in new.items():
        if section not in old:
            text = text.rstrip('\n') + f'\n\n[{section}]\n'
        for key in [k for k in old.get(section, {}) if k not in values]:
            start, _, end = keys_of(text, section)[2][key]
            line_end = text.find('\n', end)
            text = text[:start] + (text[line_end + 1:] if line_end >= 0 else '')
        for key, value in values.items():
            if key in old.get(section, {}):
                if old[section][key] == value:
                    continue
                _, at, end = keys_of(text, section)[2][key]
                put, rest = as_text(value), text[end:]
                comment = re.match(r'[ \t]+(?=#)', rest)
                if comment:                        # keep the comment in its column when there is room
                    room = max(1, len(comment[0]) + end - at - len(put)) if '\n' not in put + text[at:end] else 1
                    rest = ' ' * room + rest[comment.end():]
                text = text[:at] + put + rest
            else:
                last = keys_of(text, section)[1]
                text = f'{text[:last]}\n{key} = {as_text(value)}{text[last:]}'
    return text


def together(pc, project):
    """The settings of this PC and of a project as one."""
    return {name: {**project.get(name, {}), **pc.get(name, {})} for name in [*pc, *(n for n in project if n not in pc)]}


def apart(new, old):
    """Divide sections over (this PC, the project). old: the sections of both files as they are now."""
    result = {name: {} for name in old[0]}, {name: {} for name in old[1] if name in new}
    for name, values in new.items():
        for key, value in values.items():
            pc = name in ON_PC and (ON_PC[name] is None or key in ON_PC[name])
            pc = pc or key in old[0].get(name, {}) and key not in old[1].get(name, {})      # one that we do not know
            result[0 if pc else 1].setdefault(name, {})[key] = value
        if not values and name not in result[0]:
            result[1].setdefault(name, {})
    return result


def sections(data):
    """{'tests': {'title': {...}}} becomes {'tests.title': {...}}, as the sections are named in the file."""
    result = {}
    for name, value in data.items():
        if name == 'tests':
            result.update({f'{name}.{one}': dict(v) for one, v in value.items()})
        else:
            result[name] = dict(value)
    return result


def changed_text(text, old, new):
    try:
        result = change(text, old, new)
        good = sections(tomllib.loads(result)) == new
    except (TypeError, KeyError, IndexError, ValueError):
        good = False
    if not good:                                   # an unusual way of writing: do not touch the file
        raise Wrong('A file with settings is written in a way that this page cannot change. Nothing was saved. '
                    'Please change it by hand.')
    return result


def differences(old, new):
    """Say in words what is different between two sets of settings, one line for each."""
    lines = []
    for section in [*old, *(s for s in new if s not in old)]:
        if section not in new or section not in old:
            lines.append(f"{section}: {'new' if section in new else 'removed'}")
            continue
        a, b = old[section], new[section]
        for key in [*a, *(k for k in b if k not in a)]:
            if a.get(key) != b.get(key) or (key in a) != (key in b):
                was, now = (as_text(v[key]) if key in v else '(empty)' for v in (a, b))
                lines.append(f'{section}, {key}: {was} -> {now}')
    return lines


def cleaned(old, sent):
    """Turn what was filled in on the control page into settings. What nobody changed stays as it was in the file."""
    kinds = {(section, key): (label, kind, default)
             for page in PAGES.values() for section, key, label, kind, default, _ in (f for f in page if len(f) == 6 and not isinstance(f, str))}
    lists = {'tests': {key: rest for key, *rest in [FLOPPY, WORKBENCH, START, *ONE_TEST]}}
    new = {}
    for section, values in sent.items():
        group, _, name = section.partition('.')
        if group in lists and not re.fullmatch(r'[A-Za-z0-9_-]+', name):
            raise Wrong(f'"{name}": use only letters, digits, - and _ in a name')
        if group in lists and 'floppy' in values and not str(values['floppy']).strip():
            raise Wrong(f'Floppy Test "{name}": choose the floppy image')
        result = dict(old.get(section, {}))
        for key, value in values.items():
            if group in lists:
                label, kind, default = lists[group].get(key, (None,) * 3)[:3]
            else:
                label, kind, default = kinds.get((section, key), (None,) * 3)
            if label is None:                      # not on the page: leave it alone
                continue
            value = as_value(f'{name}, {label}' if name else label, kind, value)
            optional = value is None or kind == 'machines' and not value or value == '' and (group in lists or section == 'whdload' or key in ('disk_images', 'extra_files', 'floppy_drawer'))
            if key not in result and (optional or value == default):
                continue
            if optional:
                result.pop(key, None)
            else:
                result[key] = value
        if result or section in old or group in lists:
            new[section] = result
    for section in old:                            # sections that the page does not know
        if section not in sent and section.partition('.')[0] not in lists:
            new[section] = dict(old[section])
    return new


def as_value(label, kind, value):
    if kind == 'yes':
        return bool(value)
    if kind == 'instead':
        return [[str(name), str(own)] for name, own in value if own]
    if kind in ('list', 'steps', 'machines', 'profiles'):
        lines = value.split('\n') if isinstance(value, str) else value
        return [str(line).strip() for line in lines if str(line).strip()]
    text = '' if value is None else str(value).strip()
    if kind == 'number':
        if text and not re.fullmatch(r'\d{1,9}', text):
            raise Wrong(f'"{label}" must be a whole number, not "{text}"')
        return int(text) if text else None
    if kind == 'seconds':
        text = text.replace(',', '.')
        if text and not re.fullmatch(r'\d{1,5}(\.\d{1,2})?', text):
            raise Wrong(f'"{label}" must be a number of seconds, not "{text}"')
        return None if not text else float(text) if '.' in text else int(text)
    return text
