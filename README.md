# myUNC Scraper
Quick tools for UNC's web portal and OES using CLI or TUI interface.

## Features
- Export schedule from myUNC as ICS
- OES support
    - Export Block Schedules as ICS/PNG for subjects
    - Export currently enrolled subjects in premat as ICS
    - Check subject slots from the OES tally (notifies once when a subject
      opens, and again only after it has been full)
- Check for changes in Grades
    - Notifies through ntfy
    
# How to use
## Setup
### As an installed CLI tool
```bash
uv tool install "myunc-scraper @ git+https://github.com/DejaVu5792/myUNC-Scraper.git"
```
On first browser run, the tool offers to download the Playwright
Chromium browser for you (answer `y`); the installer runs inside the tool's
own environment, so no extra setup is needed.

To install it manually, run Playwright from the tool's environment — the
`playwright` command itself is not on your `PATH` for `uv tool` installs:
```bash
uv tool run --from myunc-scraper playwright install chromium

# On Linux, include the required system dependencies:
uv tool run --from myunc-scraper playwright install --with-deps chromium
```
If you installed the tool under a different name, replace `myunc-scraper`
with that name. Browsers are stored in the shared Playwright cache
(`~/.cache/ms-playwright`), so they are reused by dev checkouts too.

### Upgrading
Upgrade an installed tool to the latest version:
```bash
uv tool upgrade myunc-scraper
```
If you installed from a specific git ref, or want to force a clean reinstall:
```bash
uv tool install --force "myunc-scraper @ git+https://github.com/DejaVu5792/myUNC-Scraper.git"
```
Check the installed version:
```bash
myunc-scraper --version   # or: myunc-scraper -v
```

### Configuration
Settings are read with this precedence (highest first):
`environment variables` > `CLI flags` > `.env` (current directory) > `~/.config/myUNC-Scraper/config.env`

For the installed tool, generate the config file and edit it:
```bash
myunc-scraper --create-config   # creates ~/.config/myUNC-Scraper/config.env (never overwrites)
```
For development, seed it from the repo template instead:
```bash
mkdir -p ~/.config/myUNC-Scraper
cp config.env.example ~/.config/myUNC-Scraper/config.env
```
Prospectus CSVs are not shipped in the wheel. Download them from the repository into
`~/.config/myUNC-Scraper/prospectus/` when you need block schedules or the subject tracker:
```bash
myunc-scraper --download-prospectus
```

### Automatic OES refresh
Set this in `config.env` (or the environment) to refresh OES tallies before the
Subject Tracker and Slot Checker run:
```bash
AUTO_REFRESH_OES=true
```
The departments to scan are inferred from `available_subjects.csv` by looking up
the tracker's prospectus subjects or the Slot Checker's selected subjects. If the
cache does not exist, the normal `--oes-available` department workflow runs first.
Only the inferred departments are refreshed, and the result is merged into the cache.

### Shell completions (recommended)
```bash
# Bash
mkdir -p ~/.local/share/bash-completion/completions
myunc-scraper --generate-completions bash > ~/.local/share/bash-completion/completions/myunc-scraper

# Fish
mkdir -p ~/.config/fish/completions
myunc-scraper --generate-completions fish > ~/.config/fish/completions/myunc-scraper.fish
```
Restart your shell (or `source` the completion file) afterward.
### Development setup
- Setup dependencies
```bash
uv sync
uv run playwright install
```
- Update an existing checkout
```bash
git pull
uv sync
```
- Enter credentials in .env or load through using CLI arguments
### Running tests
Tests use the standard library `unittest`, so no extra dependencies are needed.
```bash
uv run python -m unittest discover -s tests -v
```
## Running
- For TUI
```bash
uv run main.py        # or: myunc-scraper
```
- For args, see help for info
```bash
uv run main.py -h     # or: myunc-scraper -h
```
- For OES Available Subjects scan (specific departments)
```bash
uv run main.py --oes-available --depts scis,cas
```
- For Slot Checker (course number or OES class code; space or comma separated)
```bash
# Tallies come from available_subjects.csv. Refresh it manually, or set
# AUTO_REFRESH_OES=true to refresh only the selected subjects' departments.
myunc-scraper --oes-available --depts scis
myunc-scraper --slot-checker --subjects BIT221L-OBa 3056
myunc-scraper --slot-checker --subjects BIT221L-OBa,3056
```
The first run of an open subject sends a notification; later runs stay quiet
until the subject has been seen full again. In the TUI, choose
**Run Slot Checker** and fuzzy-search for subjects instead of typing them.

## Data locations
Run mode is detected from where the package is imported from, not the working directory:
- **Tool mode** (installed with `uv tool install`, or any non-editable install): internal
  state (Chromium profile, change-detection baselines, `available_subjects.csv` cache) lives
  in `~/.config/myUNC-Scraper/data/`, even when you run the command from inside the repo.
  Final exports (`schedule.ics`, `oes_schedule.ics`, printout PNG/ICS, and `BlockSchedules/`)
  are written to the **directory you run the command in**. Prospectus CSVs live in
  `~/.config/myUNC-Scraper/prospectus/` after `--download-prospectus`; printout PDFs are
  user inputs — pass them via `--printout` when not in the repo.
- **Dev mode** (editable checkout, e.g. `uv run` from the repo): everything stays in the
  repo's `data/` directory.

# Disclaimer
Pure AI Slop, vibe coded, made for personal use.
