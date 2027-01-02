# VS Code, WinUAE and AMOS Professional Toolchain

Write and edit AMOS Professional programs in VS Code (or another code editor) on Windows, and compile, run, test and release them automatically with WinUAE.

**[Manual](MANUAL.md)** · [Download](https://github.com/rikponne/vscode-winuae-amospro_toolchain/releases) · [Report a problem](https://github.com/rikponne/vscode-winuae-amospro_toolchain/issues/new/choose)

## What it does

- **Compile**: makes the program from the source (`.asc`) in WinUAE, or shows the error with its line.
- **Run**: starts the program in WinUAE, on the chosen Amiga. The user controls the program. Afterwards there is a report with the log files, screenshots and videos.
- **Test**: the same, but with scripted controls: keys, joystick and mouse buttons at set times. It takes screenshots and video, and looks for errors, on one or more Amigas. A Test can also start the program from Workbench or with WHDLoad, or boot a finished floppy.
- **Edit in AMOS**: opens the program in the AMOS Professional editor, together with the files it needs. What is saved there goes back into the source on the PC.
- **Release**: makes an LHA archive, a floppy image or a WHDLoad version to share or publish.

## Ways to use it

| Way | How it works |
| --- | --- |
| **VS Code** | An extension adds the control page, with all buttons, results and settings. F5 runs the program. |
| **Another editor** | The same control page, in the browser. |
| **Command line** | For scripts, and for AI assistants that can run commands. |

All three do the same work with the same settings, and can be mixed.

## Requirements

- Windows 10 or 11. Tested on Windows 11.
- [WinUAE](https://www.winuae.net/) 6, 64 bit. Tested with 6.1.0.
- [Python](https://www.python.org/) 3.11 or newer.
- Kickstart ROMs for the Amigas to use.
- A hard disk file (or a folder) with Workbench, AMOS Professional and its compiler.
- LhA for the Amiga, to make LHA and WHDLoad archives.
- Optional: [VS Code](https://code.visualstudio.com/), WHDLoad, and a codec for video.

**ROMs, Workbench, AMOS Professional, LhA and WHDLoad are not included.**

## Limits

- **This is a beta version** (0.9.0). So far it has only been used on one PC. What is tested and what is not is in [DEVELOPMENT.md](DEVELOPMENT.md).
- Making and testing floppies works only for programs on **one floppy**. Everything else also works for larger programs.
- A **WHDLoad version** needs the names of all files that the program writes. [The manual](MANUAL.md#more-about-whdload) explains why. It is tested on one real Amiga, with one large game.

## Licence

The toolchain has the MIT licence: anyone may use, change and share it, as long as the text in [LICENSE](LICENSE) stays with it. There is no warranty. The WHDLoad wrapper is made from public domain sources of the WHDLoad developer package. Programs made with the toolchain belong to their makers.
