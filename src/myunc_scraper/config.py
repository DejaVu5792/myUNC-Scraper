"""Configuration loading for myUNC Scraper.

Settings precedence (highest to lowest):
1. Environment variables
2. CLI flags (cli.py writes them into os.environ)
3. ``.env`` in the current working directory (development)
4. ``~/.config/myUNC-Scraper/config.env`` (installed tool)
"""

import os
from pathlib import Path

from dotenv import dotenv_values

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "myUNC-Scraper"
CONFIG_FILE = CONFIG_DIR / "config.env"


def _is_repo_checkout(package_dir: Path) -> bool:
    """True when ``package_dir`` is the repository's ``src/myunc_scraper``."""
    repo_root = package_dir.parent.parent
    return (
        package_dir.name == "myunc_scraper"
        and (repo_root / "pyproject.toml").exists()
        and (repo_root / "src" / "myunc_scraper").exists()
    )


def _detect_repo() -> bool:
    """True when running from an editable/dev checkout (dev mode).

    This checks where the imported package lives, not the current working
    directory, so an installed CLI (``uv tool install``) always keeps its
    state in the user config directory even when launched from inside the
    repository.
    """
    return _is_repo_checkout(Path(__file__).resolve().parent)


IN_REPO = _detect_repo()

# Internal state (chrome profile, change-detection baselines, caches).
# Dev (in-repo): data/ — same layout as before. Tool mode: ~/.config/myUNC-Scraper/data.
STATE_DIR = Path("data") if IN_REPO else CONFIG_DIR / "data"
# Final exports (schedule ICS/PNG, BlockSchedules). Dev: data/ (unchanged). Tool mode: current directory.
EXPORT_DIR = Path("data") if IN_REPO else Path.cwd()

UPDATE_CHECKS_DIR = STATE_DIR / "update_checks"
CHROME_PROFILE_DIR = STATE_DIR / "chrome-profile"
AVAILABLE_SUBJECTS_CSV = STATE_DIR / "available_subjects.csv"
BLOCKS_DIR = EXPORT_DIR / "BlockSchedules"

# Prospectus CSVs. Dev (in-repo): the repo's prospectus/ directory.
# Tool mode: ~/.config/myUNC-Scraper/prospectus (the wheel does not ship them;
# populate it with `myunc-scraper --download-prospectus`).
PROSPECTUS_DIR = Path("prospectus") if IN_REPO else CONFIG_DIR / "prospectus"

TEMPLATE = """\
UNC_USERNAME=your_username
UNC_PASSWORD=your_password

# OES Credentials
UNC_OES_EMAIL=your_oes_email@example.com
UNC_OES_PASSWORD=your_oes_password

# NTFY (native)
NTFY_URL=https://ntfy.example.com
NTFY_TOPIC=myunc-updates
# Priority level (1-5, default: 5)
NOTIFY_PRIORITY=5

# Apprise
# Comma-separated URLs
# Examples:
#   ntfy://ntfy.sh/topic
#   telegram://bot_token/chat_id
#   discord://webhook_id/webhook_token
#   slack://hooks.slack.com/services/xxx/yyy/zzz
#   custom://example.com/webhook
APPRISE_URLS=

# Refresh OES available subjects before Subject Tracker / Slot Checker.
# Departments are inferred from available_subjects.csv when possible;
# otherwise the normal OES department workflow runs.
AUTO_REFRESH_OES=false

# FlareSolverr (Optional proxy bypass)
# FLARESOLVERR_URL=http://localhost:8191/v1

# Sock Puppet Browser (WebSocket proxy for remote Chromium instances)
USE_PUPPETBROWSER=false
# PUPPETBROWSER_URL=ws://localhost:3000
"""


def load_env() -> None:
    """Load settings from env files without overriding the environment.

    Files are applied in precedence order (highest first); existing
    environment variables (including CLI flags) always win.
    """
    for env_file in (Path(".env"), CONFIG_FILE):
        try:
            values = dotenv_values(env_file)
        except Exception:
            values = {}
        for key, value in values.items():
            if value is None:
                continue
            os.environ.setdefault(key, value)


def auto_refresh_oes() -> bool:
    """True when Subject Tracker / Slot Checker should refresh OES first."""
    load_env()
    return os.getenv("AUTO_REFRESH_OES", "false").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def create_config() -> bool:
    """Create the user config file from the built-in template.

    Never overwrites an existing file. Returns True if a file was created.
    """
    if CONFIG_FILE.exists():
        print(f"Config already exists, not overwriting: {CONFIG_FILE}")
        return False
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(TEMPLATE)
    print(f"Config template created: {CONFIG_FILE}")
    print("Edit it to add your credentials / notification URLs.")
    return True
