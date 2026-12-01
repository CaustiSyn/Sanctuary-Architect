# Sanctuary Architect: install and auto-update the Claude skill

This installs the Sanctuary Architect skill as a Claude Code plugin, which updates itself.
You need a Claude Pro (or Max) account. Pick your system: Windows, Mac or Linux (Debian/Ubuntu).

## Windows

### Part 1: Install the tools (about 10 minutes, once)

1. Press **Start**, type `PowerShell`, and open **Windows PowerShell**.
2. Install Git. Paste this, press Enter, and accept any prompts:
   `winget install --id Git.Git -e`
3. Install Python. Paste this and press Enter:
   `winget install --id Python.Python.3.12 -e`
4. Install Claude Code. Paste this and press Enter:
   `irm https://claude.ai/install.ps1 | iex`
5. **Close PowerShell and open a new one**, so it picks up the new programs.
6. Check that everything is there. Each of these should print a version number:
   `git --version`
   `python --version`
   `claude --version`

**If `claude` is "not recognized":** Claude Code is installed but not on your PATH.
Check with `Test-Path "$env:USERPROFILE\.local\bin\claude.exe"`.
- `True`: add it to your PATH, then close PowerShell and open a new one:
  `[Environment]::SetEnvironmentVariable("Path", [Environment]::GetEnvironmentVariable("Path","User") + ";$env:USERPROFILE\.local\bin", "User")`
- `False`: the install did not finish. Run step 4 again and read its output for errors.

Then follow Parts 2 to 4 below.

## Mac

1. Open **Terminal** (Cmd+Space, type `Terminal`).
2. Install Git: `xcode-select --install` and click **Install** in the window that opens.
3. Install Python 3 from https://www.python.org/downloads/ (run the downloaded installer).
4. Install Claude Code: `curl -fsSL https://claude.ai/install.sh | bash`
5. **Close Terminal and open a new one.**
6. Check: `git --version`, `python3 --version`, `claude --version` should each print a version number.

Then follow Parts 2 to 4 below.

## Linux (Debian / Ubuntu)

1. Open a terminal (Ctrl+Alt+T on most desktops).
2. Install Git, Python and curl:
   `sudo apt update && sudo apt install -y git python3 curl`
3. Install Claude Code:
   `curl -fsSL https://claude.ai/install.sh | bash`
4. **Close the terminal and open a new one.** If `claude` is not found, run
   `echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc && source ~/.bashrc`
5. Check: `git --version`, `python3 --version`, `claude --version` should each print a version number.

Then follow Parts 2 to 4 below.

## Part 2: Sign in (once)

7. In PowerShell or Terminal, type `claude` and press Enter.
8. Pick a theme, then choose **Claude account with subscription**.
9. A browser opens. Sign in with your Claude Pro account and click **Authorize**, then go back to the terminal.
10. If it asks whether to trust the folder, choose **Yes**.

## Part 3: Install Sanctuary Architect (once)

11. Inside Claude Code, type this and press Enter:
    `/plugin marketplace add CaustiSyn/Sanctuary-Architect`
12. Then type:
    `/plugin install sanctuary-architect@sanctuary-architect`
13. Turn on auto-update: type `/plugin`, open **Marketplaces**, select **sanctuary-architect**,
    and choose **Enable auto-update**. Press Esc to go back.
14. Type `/exit`, then type `claude` again to restart.

## Part 4: Use it (every time)

15. Open PowerShell or Terminal, type `claude`, and press Enter.
16. Type `/sanctuary-architect Necromancer` (or any class) and answer its three quick questions.

## Updates

Updates happen by themselves every time Claude Code starts, so there is nothing more to do.
If a new version comes out during a session, the skill notices on its next run, uses the new
version for that run, and Claude Code installs it for the next start.

To update by hand: `/plugin marketplace update sanctuary-architect`, then `/reload-plugins`.

## Without Claude Code (claude.ai upload, no auto-update)

1. Download https://github.com/CaustiSyn/Sanctuary-Architect/raw/Sanctuary-Architect/dist/sanctuary-architect-skill.zip (keep it zipped).
2. On claude.ai: **Settings > Capabilities**, turn on **Code execution and file creation**.
3. Under **Skills**, click **Upload skill** and pick the zip. Make sure its toggle is on.
4. To update later, delete the skill there and upload the zip again from the same link.
