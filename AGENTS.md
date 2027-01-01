# For AI assistants

This is a toolchain for AMOS Professional: VS Code, WinUAE and Python on Windows.

- **To use it for a program:** read [MANUAL.md](MANUAL.md). All work goes through `amiga.py`.
- **To change the toolchain itself:** also read [DEVELOPMENT.md](DEVELOPMENT.md), and update it together with the change.

## Rules

- Never commit or share ROMs, Workbench, AMOS files, WHDLoad, LhA, disk images, `settings.toml` or the folder `local` of a project.
- Never write to a disk file while an emulator has it open. Work on copies of the user's disks and WinUAE configurations.
- Only close a WinUAE that you started yourself. The user or another assistant may be using it. Only one Test or Run can go on at a time.
- A Run takes the mouse and the keyboard. Ask the user first. A Test does not take them.
- Never invent results. Say what was tested, with what (real WinUAE or a real Amiga), and what was not.
- Never publish a picture of the start screen or the "About" screen of AMOS: it shows the registration of the user.
- The toolchain works for every AMOS program. Do not add anything for one program, and do not change the source of a program to suit the toolchain.
- Keep it simple: a few readable Python files, one file with settings for the PC and one for each project, and nothing that only works with one AI assistant or in one place on the disk.
