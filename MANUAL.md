# Manual

What the toolchain is and what it needs is in [About](README.md).

- **[Setting up the Toolchain](#setting-up-the-toolchain)**: [WinUAE](#1-winuae) · [Workbench and AMOS disk](#2-the-workbench-and-amos-disk) · [Toolchain](#3-the-toolchain) · [First project](#4-the-first-project) · [Optional extras](#5-optional-extras)
- **[Using the Toolchain](#using-the-toolchain)**: [Control page](#the-control-page) · [Run](#run) · [Compile](#compile) · [Edit in AMOS](#edit-in-amos) · [Test](#test) · [Release](#release) · [Disk images](#disk-images) · [Results](#results-and-log-files)
- **[More about Tests](#more-about-tests)**
- **[More about WHDLoad](#more-about-whdload)**
- **[More about the settings](#more-about-the-settings)**
- **[Command line](#command-line)**
- **[Updating the Toolchain](#updating-the-toolchain)**

# Setting up the Toolchain

Steps 1 to 3 are done once for each PC, step 4 once for each project.

## 1. WinUAE

WinUAE must already work, and have a saved configuration for every Amiga to use. The toolchain calls these **hardware profiles**. Needed are:

- **One fast machine for the compiler and the AMOS editor.** Recommended: 68020 or better at the fastest speed, not cycle-exact, with some Fast RAM, and Kickstart 2.0 or newer.
- **One for each Amiga to test on**, for example an A500 and an A1200, each with its own Kickstart.

The toolchain takes the CPU, chipset, ROM, RAM, speed and floppy drives from them, and adds its own disks.

## 2. The Workbench and AMOS disk

One disk is enough: a hard disk file (`.hdf`), or a folder of the PC. It must have:

- **Workbench 2.0 or newer**, installed in the normal way, so that it starts by itself with the hardware profile of the compiler.
- **AMOS Professional**, in any drawer.
- **The AMOS Professional Compiler**, installed in that same AMOS: `APSystem/APCmp` must be there.
- **Every extension that the source uses**, installed in AMOS: the library in `APSystem`, and its name in the AMOS configuration (`AMOSPro_Interpreter_Config`).

Only for a disk file with its own partition table (RDB): fill in the Amiga name of the partition with Workbench under Settings, Paths, at "Its Amiga name". The page only shows that field for such a disk.

A quick check: start this disk in WinUAE, and open and compile the program in AMOS manually. If that works, it works here too.

## 3. The toolchain

1. Download `AMOS_toolchain_0.8.0.zip`, or the same file with a higher number, from the [newest release](https://github.com/rikponne/vscode-winuae-amospro_toolchain/releases) and unpack it in any place.
2. Open a Command Prompt in that folder: open the folder in File Explorer, click in the address bar at the top (it shows the path of the folder), type `cmd` and press Enter. Then type `python -m pip install amitools` and press Enter.
3. Only for VS Code: type `python amiga.py extension --install` in the same Command Prompt, and restart VS Code. Do this again if the toolchain folder is moved.
4. Only if LhA is not in `C:` on the Workbench and AMOS disk yet: download [lha.run](https://aminet.net/package/util/arc/lha) from Aminet and put it in the toolchain folder. It is needed to make LHA and WHDLoad archives.

For VS Code, the extension **AMOS Professional** (`docster.amos`) is also recommended. It gives colours, help and snippets, but does not compile or test.

## 4. The first project

A project is a folder on the PC with two things in it:

- **The source**: the AMOS program, saved as text (`.asc`).
- **The program drawer**: the folder that a user of the program gets, with everything the program needs to run.

For example:

```text
MyGameProject              the project
    MyGame.asc             the source
    MyGameFolder           the program drawer
        MyGame.info        the icon of the program
        pictures           files that the program loads
        music
    MyGameFolder.info      the icon of the program drawer
    local                  made by the toolchain
        project_settings.toml
        out                everything the toolchain makes: programs, releases, disk images and reports
```

The names are free, and the source can also be in a folder of its own.

1. Open the control page with the project:
   - **VS Code**: open the folder of the project, and click **AMOS** in the bar at the bottom.
   - **Another editor**: double-click `Control page.cmd` in the toolchain folder. Press "Choose project folder" and choose the folder.
2. Go to **Settings** and fill in what belongs to the PC. This is only needed the first time.
   - **Paths**: the WinUAE program, the Workbench and AMOS disk, and where AMOS is on it, such as `SYS:Programs/AMOS_Pro`.
   - **Hardware profiles**: select the Amigas to run and test programs on, and the fast machine for the compiler and the AMOS editor. These are later selectable for those actions.
   - **Compiler and editor**: choose the fast machine.
3. Fill in what belongs to the project, on the page **Paths**:
   - **Source**: the `.asc` file.
   - **Program drawer**: the folder described above.
   - **Program name**: the file name of the compiled program in that drawer, for example `MyGame`.
4. Press **Save all settings**. This also checks everything, and says what is still missing.

After that, press Run on the page Actions to try it.

### What is in the program drawer

Put everything in it that the program loads, such as pictures, music, samples and data, in the places where the program looks for them.

The **compiled program** is not needed, as the toolchain always uses the newest one it creates.

The toolchain will include **standard icons** in case the program and its drawer don't have them yet. To use own icons, place the program icon (`MyGame.info`) in the program drawer, and the drawer icon (`MyGameFolder.info`) next to the program drawer.

### Special cases

Most programs do not need this. Two more folders can be added to a project:

```text
MyGameProject
    MyGameFolder           the program drawer
    Floppy
        MyGameFolder       the program drawer for floppy, with smaller files
    ExtraFiles             the extra files for the disk
        S
            Startup-Sequence
        C
        Libs
```

The names `Floppy` and `ExtraFiles` are free. The toolchain only uses these folders after they are chosen on the control page: go to **Settings, Paths**, and click **More options** below the settings of the project. The settings have the names below.

**Extra files for the disk** is for disks that start the Amiga: floppy images, hard disk images and memory card images. The toolchain normally makes the start-up script for these by itself. A folder with extra files is only needed for:

- an own start-up script: `S\Startup-Sequence`, saved with Unix line ends (LF);
- Workbench commands (in `C`) or libraries (in `Libs`) that the program uses. Mind their licence when sharing the program.

**Program drawer for floppy** is for a program that is too large for a floppy. It is a copy of the program drawer with smaller files, for example packed ones. Only the floppy image is made from it. Without it, the floppy image is made from the normal program drawer.

**Other folder for hard disk images** is for saving the images of "Make hard disk image" and "Make memory card image" in another place, for example outside the project. Without it, they come in `local\out\hd_images`.

## 5. Optional extras

### A codec, for video

Recommended is **x264vfw**. The codecs that come with Windows make very large files.

1. Install [x264vfw](https://sourceforge.net/projects/x264vfw/), with its 64 bit part `x264vfw64`.
2. In WinUAE, on the page Output, tick Video, choose "x264vfw - H.264/MPEG-4 AVC codec" and press Configure:

   | Setting | Value | Why |
   | --- | --- | --- |
   | Preset | Ultrafast | No stutter |
   | Zero Latency | on | Needed to make the `.mp4` |
   | Rate control | Single pass - ratefactor-based (CRF) | The same quality all the time |
   | Ratefactor | 20 | Lower is better and larger |
   | VirtualDub Hack | on | |

3. On the same page, tick Audio and choose PCM, 48000 Hz, 16 bit, stereo.
4. Close WinUAE in the normal way, so that it keeps these choices.

### WHDLoad

Only needed to test a WHDLoad version. See [WHDLoad Test](#whdload-test).

# Using the Toolchain

Everything can be done on the control page. It is the same page in VS Code and in the browser.

The toolchain always works on copies. The Workbench and AMOS disk, the program drawer, the floppy images and the WinUAE configurations are never changed.

## The control page

| Page | What is there |
| --- | --- |
| **Actions** | Run, Compile and edit, Tests, Release and Disk images |
| **Results** | The reports of every Run and Test, to open or delete |
| **Settings** | All settings, with an explanation of each |
| **Help** | This manual, and About |

### In VS Code

- **AMOS**, in the bar at the bottom, opens the control page.
- **F5**, with the source open, runs the program. Shift+F5 stops it. It is no debugger: it does not stop at a line.
- **Run and Debug** and **Testing**, on the left, also have buttons to run the program and to start a Test.

The project is the folder that is open. The source, and open files in the program drawer, are saved automatically before they are used.

### With another editor

Double-click `Control page.cmd` to open the page in the browser. It is only on the PC itself, not on the internet, and stops by itself about five minutes after it is closed. The project is chosen at the top.

- **Save the source before pressing a button.** The first line of the messages says when the file was last saved.
- **Turn on automatic reloading in the editor**, because "Open in AMOS" and "Fix indentation" change the source file. In Notepad++ this is "File Status Auto-Detection", under Settings, Preferences, MISC.

## Run

Compiles the program if the source has changed, and starts it on the chosen hardware profile. WinUAE becomes the active window. The middle mouse button gives the mouse back to Windows.

The control page has buttons for screenshots and video. Press **Stop** to end the Run and see the report. Closing WinUAE also works, but then the last screen is not in the report.

## Compile

Makes the program from the source. If there is a mistake in the source, the message shows the line. In VS Code, that line also gets a red underline, and a click on the message goes to it.

This button is not needed before a Run or a Test: these compile by themselves. The program comes in `local\out\compiled_program\`.

The compiler runs on an Amiga, so a WinUAE window opens. It closes when the program is ready. To keep it open for the next time, tick "Keep WinUAE open after compiling or editing" under Settings, Compiler and editor. That saves a few seconds each time. When AMOS is open, it is compiled in the same WinUAE, and that one stays open.

## Edit in AMOS

**Open in AMOS** opens the program in the AMOS Professional editor, with its files.

After editing in AMOS:

1. **Amiga + S** (left or right) saves. The changed lines go into the source on the PC. All other lines stay as they were.
2. **F2** checks the program. Wait a second after saving, or AMOS can miss it. An error also shows on the control page and in VS Code, with its line. If you press F2 before you save, the line can be wrong. After "No errors" the last error disappears.

A small Windows message with these keys appears when AMOS opens. Tick "Don't show this again" if you know them. It can be switched on again under Settings, Compiler and editor.

Also:

- **F1 runs the program.** When it has ended without an error, the last error disappears too.
- **The source can be changed on the PC at the same time.** If the same place was changed on both sides, the source is left alone, and the version from AMOS is saved next to it as `….from_amos.asc`.
- **Quit AMOS when done.**

If AMOS reports "Out of variable space", raise "Set Buffer in the editor (KB)" under Settings, Compiler and editor, More options. A good first try is 64. This only changes the copy for the editor: the `Set Buffer` in the source stays the same.

### Fix indentation

Does the same as Indent (F3) in AMOS, but directly in the source. Only the spaces in front of the lines change. If a block is not complete, such as a `Next` without `For`, it shows the line and changes nothing.

## Test

A Test starts the Amiga, follows its steps by itself, and makes a report. It runs in the background, so other work on the PC can go on. Do not click in its WinUAE window, or the keyboard and mouse go to the program too.

| Kind | Starts from | Good for |
| --- | --- | --- |
| **Quick Test** | A temporary hard disk with only the program | Everyday use |
| **Workbench Test** | Workbench, by opening the icon of the program | A user with a hard disk |
| **WHDLoad Test** | Workbench, with the WHDLoad version | A user with WHDLoad |
| **Floppy Test** | A finished floppy image (`.adf`) | A user with a floppy |

Add a Test on the control page, under **Settings, Run and Tests**. The page checks the steps while they are typed. A simple Test has these steps:

| Step | What happens |
| --- | --- |
| `wait 40` | Waits 40 seconds, until the program has started |
| `shot title` | Takes a screenshot with the name `title` |
| `key Space` | Presses the space bar |
| `wait 10` | Waits 10 seconds |
| `shot game` | Takes another screenshot |

A Test fails when:

- the Amiga crashes, the report then explains the guru number;
- the program stops with an error, such as "Out of variable space";
- the Amiga asks for something, such as "Please insert volume";
- the program wrote an [error file](#results-and-log-files).

**Look at the screenshots too.** The screen is only checked at the end of the Test. A program that hangs, or shows an error in its own letters, is not noticed.

There can be one Run or Test at a time, for all projects together. All steps and possibilities are in [More about Tests](#more-about-tests).

## Release

Makes a version of the newest program to share or publish:

- **LHA archive**: the program drawer, for a user with a hard disk. The user unpacks it and starts the program from Workbench. It is packed on the Amiga with the real LhA, and then checked. [Extra files for the disk](#special-cases) are not in it, because that hard disk has Workbench already.
- **Floppy image (.adf)**: a floppy that starts the program. Only for programs that fit on one floppy of 880 KB. If it does not fit, the message says how much room is needed.
- **WHDLoad archive**: optional and experimental, for users who have WHDLoad. See [More about WHDLoad](#more-about-whdload).

Each one comes in `local\out\release\`, in its own folder with the date and time.

## Disk images

For own use, to try the program on another emulator or a real Amiga:

- **Hard disk image (.hdf)**: for an emulator, such as WinUAE or FS-UAE. Boot it, or attach it to a Workbench and start the program from there.
- **Memory card image (.img)**: for a real Amiga that starts from a CF or SD card. Write it to the card with Win32 Disk Imager or balenaEtcher. Copying the file to the card does not work.

**Writing the image erases everything on the card.** Use a spare card, not the one with Workbench on it, and check that the right drive is chosen.

Both come in `local\out\hd_images\`, with the date and time in the name.

## Results and log files

Every Run and every Test has its own folder in `local\out\results\`. The report in it, `results.html`, opens by itself and can be opened again under **Results**. The folder also has the screenshots, the videos, and every file that the program made or changed. Old results can be deleted.

A program can write log files itself. Name them under **Settings, Log files**:

- **Files to show in the report**: the report shows their text.
- **Files that mean an error**: files that the program only writes when something is wrong. If one is there, the Test has failed.

Write only the name, without a drawer. `*` is allowed, such as `*.log`. Files in `RAM:` cannot be collected.

# More about Tests

## All steps

| Step | Meaning |
| --- | --- |
| `wait 10` | Wait 10 seconds |
| `key F5`, `key Ctrl+C` | Press a key, or keys together |
| `hold Space 0.5` | Hold a key for half a second |
| `key JoyFire`, `hold JoyRight+JoyFire 2` | Press fire, or move the joystick, also together |
| `key MouseLeft` | Click a mouse button |
| `type hello` | Type text (American keyboard) |
| `shot map` | Screenshot, saved as `map.png` |
| `video start`, `video stop` | Record video with sound |
| `event JOY1_LEFT 1` | Any input event of WinUAE; 1 is on, 0 is off |

- **Keys**: letters, digits, `F1` to `F10`, `Esc`, `Tab`, `Ctrl`, `CapsLock`, `Shift`, `Alt`, `Amiga` (right), `LAmiga`, `Space`, `Up`, `Down`, `Left`, `Right`, `Help`, `Del`, `Backspace`, `Return`, `Enter` (keypad).
- **Joystick (port 2) and mouse (port 1)**: `JoyUp`, `JoyDown`, `JoyLeft`, `JoyRight`, `JoyFire`, `JoyFire2`, `MouseLeft`, `MouseRight`. Moving the mouse is not possible yet.
- `key` presses for 0.1 second. Use `hold` to walk or steer.
- After a key, `wait` before the next `shot`.

## Screenshots and video without steps

Every Test also has three fields for this, below its steps (**Settings, Run and Tests**). All three are optional.

| Field | Example | What happens |
| --- | --- | --- |
| **Screenshot every (seconds)** | `5` | Takes a screenshot every 5 seconds, during the whole Test. The shortest is 0.5 |
| **Video from (second)** | `50` | Starts a video 50 seconds after the Amiga is switched on |
| **Video to (second)** | `65` | Stops the video after 65 seconds. Empty: at the end of the Test |

Video needs a [codec](#a-codec-for-video).

## On several Amigas

Select more than one hardware profile for a Test. It runs on them one after the other, and ends with one report. Let the waits fit the slowest machine.

A project from another PC can ask for a hardware profile that is not there. The control page then asks which one to use instead.

## Workbench Test

Starts Workbench from a temporary copy, and opens the icon of the program, as a user would. The program can behave differently here, because Workbench is still running and takes memory.

- **Workbench needs time to start**, so let the steps wait longer than in a Quick Test. Without steps, or a time at "Video to", the Test does not start.
- **The disk** is a copy of the Workbench and AMOS disk, so there is nothing to choose. Its Workbench must fit the Kickstart of the hardware profile. Tick "Use another disk" for another Workbench disk, for example for an Amiga with an older Kickstart.

How the program is started depends on the version of Workbench:

| Workbench | How the program starts |
| --- | --- |
| **3.2, 3.5 and 3.9** | The toolchain tells Workbench to open the icon. This is the same as a double-click. |
| **2.0, 2.1, 3.0 and 3.1** | These versions cannot be told to open an icon. So the toolchain copies the program and its files to the drawer `WBStartup`, on the temporary copy of the disk. Workbench starts everything in that drawer by itself. |

With `WBStartup` the program is also started by Workbench, but from another drawer, and while Workbench is still starting. So for a final check on one of these, start the program once manually with a double-click. The report says which way was used.

## WHDLoad Test

Makes the [WHDLoad version](#more-about-whdload) of the program, and opens its icon from Workbench. It needs the same as a Workbench Test, and also:

- on that Workbench disk, `C:WHDLoad` from [whdload.de](https://www.whdload.de), and `kick40063.A600` with `kick40063.A600.RTB` in `Devs:Kickstarts`. With a 68020 or better, `kick40068.A1200` or `kick40068.A4000` with its `.RTB` file is also good;
- a hardware profile with about 4 MB of Fast RAM.

WHDLoad writes the files of the program after the program has ended. So let the Test end the program, with its own Quit or the Quit key of WHDLoad (normally `key F10`), and wait a few seconds more.

## Floppy Test

Starts a copy of a finished floppy image. With `*` in the name, such as `local\out\release\*.adf`, it takes the newest one.

- **Nothing is compiled**: the floppy is tested as it is. A note appears when the source is newer.
- **A floppy loads slowly**, as on a real Amiga, so use longer waits.
- **Only for programs on one floppy.** Changing floppies during a Test is not possible.

## Long Tests on an unattended PC

**A locked PC can spoil Tests.** On some PCs, mostly laptops, Windows then goes to standby, and WinUAE makes no screenshots or video. The report says "Look" when pictures are missing because of that.

Before leaving the PC with a series of Tests:

1. Press the Windows key, type "screen saver" and open "Change screen saver". Remove the tick at "On resume, display logon screen". Anyone near the PC can then use it.
2. In the Windows settings, under System, Power, set the screen and sleep to "Never" when plugged in. Keep a laptop plugged in.
3. Do not lock the PC (Windows key + L).

# More about WHDLoad

WHDLoad is a program that many Amiga users have on their hard disk, to start games from there. It puts Workbench aside and gives the program an Amiga of its own. The toolchain always uses Kickstart 3.1 for that, because an AMOS program cannot quit properly on 1.3 there.

**Make WHDLoad archive**, on the page Actions, makes a version of the program for these users. It is an `.lha` file that they unpack on their hard disk.

**This is experimental.** Always test this version on a real Amiga before publishing it: start the program, save something, quit, and start it again.

**To go back to Workbench**, the program can end by itself (`End` in AMOS), or the user can press the Quit key of WHDLoad. That is F10, unless the user has chosen another key in the WHDLoad settings.

**A user needs** WHDLoad with its Kickstart 3.1 files (see [whdload.de](https://www.whdload.de)), and enough memory:

- **Chip RAM**: at least the amount chosen under Settings, WHDLoad. That is 1 MB, if it was not changed.
- **Fast RAM**: about 4 MB is a safe amount for most programs. A program with large files needs more.

**Under Settings, WHDLoad:**

- **Name**: each program needs its own name, and new versions keep it. WHDLoad can use it for the drawer with saved files. Without a choice it is the program name.
- **Copyright line**: WHDLoad can show it at the start.
- **Chip RAM and other RAM**: 1024 KB of each is good for most programs.

**Name all files that the program writes** under Settings, Log files, also high scores and settings. The WHDLoad version then has them already, empty, and the program must accept such an empty file. Without this, WHDLoad can hang after the program has ended when there is less than 4 MB of free memory, and nothing is saved. This is a fault in WHDLoad, seen in 19.1 and 21.0.

**In the `.lha` file** are the icon to open (`MyGame.slave`) and the drawer `data` with the program. [Extra files for the disk](#special-cases) come in `data` too, except their `Startup-Sequence`. Mind the licence of Workbench files there.

**Keep the word `PRELOAD` in the icon.** WHDLoad then reads all files before the program starts. Without it, the music stops each time a file is loaded. A menu that does not read icons needs the same word in its own start script: `WHDLoad MyGame.slave PRELOAD`.

# More about the settings

Each setting is explained on the control page, under Settings. This chapter is only about where they are kept, and about a few that are not on the page.

The control page keeps the settings in two files:

| File | For |
| --- | --- |
| `settings.toml`, in the toolchain folder | This PC, all projects |
| `local\project_settings.toml`, in the project folder | One project |

They can also be edited manually. `settings.example.toml` and `project_settings.example.toml` explain every line. Saving on the control page keeps all comments.

**Include the folder `local` of a project in backups**, because the project settings are in it. Its folder `out` has everything that the toolchain makes, and can be emptied without losing the settings.

For a project in Git: the toolchain puts a `.gitignore` in `local`, so nothing in it is shared. Change that `.gitignore` to share the settings too.

**Only in the files**, not on the control page:

- `extra`, under `[compile]` in `settings.toml`: lines for the WinUAE configuration of the compiler, for example `extra = ['z3mem_size=128']` for less Fast RAM.
- `disk_mb`, under `[test]` in the project settings: a larger hard disk image, in MB. Normally the size fits the files, with free space, and is at least 12 MB.
- `install_to`, under `[project]` in the project settings: places where `build --install` copies the program to.

# Command line

For scripts and AI assistants. Each command starts with `python` and works on the project of the current folder, or of a folder above it. From another place, put the project folder first: `python amiga.py --project FOLDER build`.

| Command | What it does |
| --- | --- |
| `amiga.py page` | Opens the control page |
| `amiga.py check` | Checks whether everything is there |
| `amiga.py build` | [Compiles](#compile). `--install` also copies the program to the places in `install_to` |
| `amiga.py start` | Compiles if needed and starts the program, and leaves WinUAE open. `--front` makes it the active window, `--record` records a video |
| `amiga.py send "key F5" "wait 10" "shot map"` | Does [steps](#all-steps) in that WinUAE |
| `amiga.py stop` | Stops it and makes the report |
| `amiga.py test NAME` | Compiles if needed and does a [Test](#test). `--show` opens the report |
| `amiga.py test NAME --repeat 100` | The same many times, each from a fresh start. Stops at the first error; `--keep-going` goes on and counts them |
| `amiga.py edit` | Opens the program in the [AMOS editor](#edit-in-amos) |
| `amiga.py edit --validate` | Also presses F2 (Test), and brings back an error with its line |
| `amiga.py edit --run` | Also runs it there (F1), and brings back an error with its line. With `--steps "wait 30" "shot editor"` it does those steps and closes |
| `amiga.py indent` | [Fixes the indentation](#fix-indentation) |
| `amiga.py disk` | Makes a [hard disk image](#disk-images). `--card` makes a memory card image |
| `amiga.py release lha`, `release adf`, `release whdload` | Makes a [release](#release) |
| `amiga.py close` | Closes the WinUAE of the compiler, and the AMOS editor with it |
| `amiga.py extension --install` | Installs the extension for VS Code |
| `amiga.py vscode` | Adds tasks to VS Code, to use it without the extension |
| `amiga.py update` | Gets the newest version of the toolchain |

With `test` and `start`, `--machine NAME` uses another hardware profile for once, and `--as-is` uses the program that is already in the program drawer, without compiling.

A command that worked ends with exit code 0, any other with 1 and one clear message.

**For an AI assistant:** let its instructions file (such as `CLAUDE.md` or `.github\copilot-instructions.md`) name `amiga.py` with its full path, and this manual.

# Updating the Toolchain

The toolchain is installed once on a PC, for all projects, so one update is enough. Nothing is updated without confirmation.

**With the button.** Once a day the control page asks GitHub whether there is a newer version. If so, the button **Update available** appears at the top. It shows what is new, and a click on **Update** does everything. Click "Restart Extensions" if VS Code asks for it.

- Settings, projects and results are not touched.
- The new version is tried first. If it does not start on this PC, the old one stays.
- The update waits while the toolchain is busy, or while a Run or AMOS is open.

Nothing about the PC or the projects is sent. The daily check can be switched off under **Settings, Updates**. "Check for updates" is there too, and always works.

**Manually**, if the button does not work:

1. Close AMOS and every WinUAE of the toolchain.
2. Download the ZIP of the newest version, unpack it, and copy its contents over the old toolchain folder. Keep `settings.toml`; it is not in the ZIP.
3. For VS Code: open a Command Prompt in that folder and type `python amiga.py extension --install`. Click "Restart Extensions" if VS Code asks for it, or restart VS Code.

**Back to the old version:** the button keeps the old files in `out\before_update`, in the toolchain folder. Copy the contents of the folder with the old version over the toolchain folder, and do step 3.

**Only for a toolchain folder made with `git clone`:** the button works there too, and uses Git. If files of the toolchain were changed, it does not update, and names those files. To go back to an older version, use Git.
