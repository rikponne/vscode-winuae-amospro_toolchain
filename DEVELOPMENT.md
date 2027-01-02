# Development notes

For anyone who wants to change the toolchain. How to use it is in [MANUAL.md](MANUAL.md).

## Design

- **Only AMOS Professional.** C, assembler and Blitz Basic already have toolchains for VS Code.
- **For every AMOS developer**, with or without VS Code and with or without an AI assistant. The control page, the command line and the extension do the same work through `amiga.py`.
- **Nothing copyrighted is included**: no ROMs, Workbench, AMOS, WHDLoad or LhA.
- **Two settings files**: `settings.toml` for the PC, and `local\project_settings.toml` for each project. `ON_PC` in `settings_text.py` says what belongs to the PC.
- **Always on copies.** The disks of the user, the program drawer and the WinUAE configurations are never changed.
- **A hardware profile is only the name of a WinUAE configuration.** CPU, ROM, RAM and drives are chosen in WinUAE, not here.
- **Two WinUAEs**: one fast machine for the compiler and the AMOS editor, and one for a Run or a Test. The first one closes when the work is done, unless `keep_open` is on or AMOS is open in it (`close_when_ready`).
- **The program drawer is the starting point**: the drawer that a user of the program gets. Every disk image and archive is made from it.
- **A Run is for a person**: WinUAE comes to the front and takes the mouse. **A Test plays by itself** in the background.
- **Floppies only for programs on one floppy.** More floppies, packing files and special boot code are left to a script of the developer.

## How it works

**WinUAE**

- It is controlled through the named pipe `\\.\pipe\WinUAE`, for example `EVT KEY_F5 1` and `IPC_QUIT`. The answer 404 is normal. Only the first WinUAE gets the pipe, so the scripts hold the name while the machine of the compiler starts.
- WinUAE starts in the background and stays muted, also when it becomes active right after that. `wake_sound` goes to the taskbar and back, and then there is sound.
- Windows 11 slows a minimized WinUAE down to about 68%. `full_speed` switches that off for that one WinUAE.
- In standby WinUAE makes no pictures. `stay_awake` keeps the PC awake during a Test, but not when it is locked. Then missing pictures give "Look" and not "Failed".
- Only one compile WinUAE is open: compiling closes those of other projects. Each command locks one byte of `compile_machine.lock` until it ends, so a machine in use is left alone, and so is one with AMOS open in it.

**AMOS**

- The command line compiler (`APCmp`) reads the `.asc` source itself. Its line numbers for a `.asc` are 1 too high; the scripts correct that.
- With only `TOKEN`, `APCmp` makes the `.AMOS` program but does not test it. A `Next` without `For` comes through.
- AMOS started with a file name leaves almost no room for text in the editor. So the scripts start it empty, and load the program with Right Amiga + L.
- `amos_screen.py` reads messages from the screen of AMOS, with the font from the user's own Kickstart ROM. "No errors" is only there for 1.4 seconds, so while AMOS is open a thread (`film`) lets the Amiga take pictures all the time, and the rest of the work goes on next to it. The start screen shows the registration, so pictures that are made only to read are deleted at once.
- In the editor, `Data` must come directly after its label, and a large program can need a higher `Set Buffer`. Both are only changed in the copy for the editor.
- F2 can store a keyword in another way: `Colour` after `=` changes from 0D1C to 0D2C. The text then has another space, so `merge` compares lines without the spaces that AMOS chooses (`without_spaces`).
- An empty screen can be a running program or the direct mode. So after F1 an error only disappears when AMOS shows "End of program". The page and the extension look for the line `AMOS: no errors`, and keep only the last error of AMOS.
- AMOS reports "Overflow" where a compiled program goes on. A program that holds the blitter (`OwnBlitter`) at that moment freezes in the editor.

**Starting on the Amiga**

- Kickstart 1.3 has no `CD` in its Shell, so a disk image gets a small one (`cd.s`).
- `Execute` of Workbench 2.04 loses its place in the script that called it. The start-up script of the compiler uses `Run` for each job.
- A Workbench Test uses ARexx on Workbench 3.2, 3.5 and 3.9 to open the icon. On 2.0 to 3.1 it starts the program from `WBStartup`, with the tool type `DONOTWAIT`.
- The disk of a Workbench Test or WHDLoad Test is only saved (`workbench_disk`) when "Use another disk" is ticked. Without it the test follows the Workbench and AMOS disk of the PC, so the project also works on another PC.
- Such a test without steps, and without `video_to`, is refused before anything starts (`check_length`): it would end before Workbench is there.
- An `.hdf` has no partition table, so WinUAE can choose the drive name and which disk starts. A memory card image has one (RDB), because a real Amiga needs it.
- A second floppy drive costs about 19 KB of Chip RAM. A program that uses all memory can stop because of it.

**The control page and the extension**

- `amiga.py page` listens on 127.0.0.1 only, with a secret part in the address that is new each time. The buttons start `amiga.py` as separate programs.
- The extension only talks to that page and starts it when needed. `amiga.py extension` packs it, with the place of the toolchain folder and of Python in it. So there is no ready-made extension to download.
- A page that is open renews itself when files of the toolchain change: it starts the new version, which takes over the same address (`hand_over` and `take_over` in `control_page.py`). Not while something is busy. If the new files do not start, the old page goes on.

**Updates and releases**

- `update.py` asks GitHub for the list of releases, once a day, and not before there is a `settings.toml`. It starts a new version in its own folder before it replaces anything. A clone is updated with Git.
- The version of the whole toolchain is the one in `vscode_extension\package.json`. Every release needs a higher version there, and a tag with the same number, such as `v0.9.0`. A release with another number is refused.
- Add a ZIP with a clear name to each release, because GitHub calls its own files "Source code": `git archive --format=zip --prefix=AMOS_toolchain/ -o AMOS_toolchain_0.9.0.zip v0.9.0`. The update does not use it.
- The text of a release is what the control page shows before an update, as plain text. Keep it short.

**WHDLoad**

- `whdload.slave` is one wrapper for every program. `whdload.py` puts the name, the copyright line and the memory in it. If `whdload.s` changes, the marks that `whdload.py` looks for must stay.
- Always Kickstart 3.1: a compiled AMOS program cannot stop safely on 1.3.
- WHDLoad names the drawer with saved files after the wrapper, so each program needs its own name.
- **A fault in WHDLoad 19.1 and 21.0:** with less than 4 MB free, it can stay for ever at a file that is new and not written yet, when it frees its list of files after the program. That is before it writes the files and gives the memory back. So the archive has those files already, empty (`files_to_come`). `NOWRITECACHE` also helps, but then the music stops while a file is written.

## Files in this folder

| File | What |
| --- | --- |
| `Control page.cmd` | Opens the control page with a double-click |
| `amiga.py` | The commands. Everything else starts here |
| `README.md`, `MANUAL.md` | About the toolchain, and how to use it |
| `settings.example.toml`, `project_settings.example.toml` | The settings of a PC and of a project, explained |
| `AGENTS.md` | Rules for AI assistants |
| `DEVELOPMENT.md` | For changing the toolchain: how it works and what is tested |
| `LICENSE` | The licence |
| `vscode_extension` | The extension for VS Code. It uses the control page for all work |

**In `toolchain`**, the other Python files:

| File | What |
| --- | --- |
| `control_page.py`, `control_page.html` | The control page: the part on the PC and the part in the browser |
| `help_page.py` | Shows the texts under Help on the control page |
| `projects.py` | Finds the project and its settings |
| `settings_text.py` | Which settings there are, and changing them in the files |
| `update.py` | Looks for a newer version and puts it in place |
| `winuae.py` | Starts WinUAE, presses keys, takes pictures |
| `keys_message.py` | The Windows message with the keys when AMOS opens |
| `results_page.py` | The report of a Run or a Test |
| `workbench.py` | Starts a program from Workbench: the scripts for that, the standard icons, and reading versions, partitions and icons |
| `whdload.py` | Makes the WHDLoad version: the scripts, the icon and the wrapper |
| `video.py` | Makes an `.mp4` of a WinUAE video for the browser |
| `amos_text.py` | Reads an `.AMOS` program and puts edits into the source |
| `amos_indent.py` | Indents the source |
| `amos_screen.py`, `dos_screen.py` | Read the text on the screen of AMOS and of the Amiga |

**In `amiga_programs`**, what runs on the Amiga:

| File | What |
| --- | --- |
| `whdload.slave`, `whdload.s` | The WHDLoad wrapper, and its source |
| `uaecmd.s`, `pause.s`, `cd.s` | Sources of small programs that are inside `winuae.py` and `workbench.py` |

## Tested

In WinUAE 6.1.0 on one PC with Windows 11, with a large game and with small programs:

- compiling, compile errors, and the AMOS editor with changes and errors that come back;
- Run and Quick Tests on Kickstart 1.3, 2.04, 3.1 and 3.2, with screenshots, video, joystick and mouse buttons;
- Workbench Tests on 2.04, 3.0 and 3.2, Floppy Tests on 1.3, and WHDLoad Tests on 3.0 and 3.2;
- the standard icons on Workbench 2.04, 3.0 and 3.2;
- the LHA archive, the floppy image, the hard disk image, the memory card image and the WHDLoad archive;
- the extension in VS Code 1.151.1.

On a real Amiga (A500 with ACA500plus): the LHA archive on Workbench 3.2, and the WHDLoad archive with the large game.

The update button, from 0.8.0 to 0.9.0 with the real GitHub: inside VS Code in a folder made with Git, and in a browser with the ZIP.

## Not tested yet

- the set-up on another PC;
- starting a program from the standard icon on Workbench 1.3;
- starting a WHDLoad version from AGS, and one with `extra_files`;
- the floppy, hard disk and memory card images on a real Amiga;
- the hard disk image in FS-UAE;
- Tests from Workbench 3.5 and 3.9, and from a disk with a partition table (RDB).
