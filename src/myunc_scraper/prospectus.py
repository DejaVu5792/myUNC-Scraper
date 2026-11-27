"""Download the repository's prospectus CSVs for installed-tool use.

The wheel only packages ``src/myunc_scraper``, so the ``prospectus/`` directory
from the repository is not available to ``uv tool install`` users. This module
fetches those CSVs into ``~/.config/myUNC-Scraper/prospectus/``.
"""

import os
from pathlib import Path

import requests

from .config import PROSPECTUS_DIR

REPO_OWNER = "DejaVu5792"
REPO_NAME = "myUNC-Scraper"
REPO_REF = os.getenv("MYUNC_PROSPECTUS_REF", "master")

CONTENTS_API = f"https://api.github.com/repos/{REPO_OWNER}/{REPO_NAME}/contents/prospectus"
RAW_BASE = f"https://raw.githubusercontent.com/{REPO_OWNER}/{REPO_NAME}/{REPO_REF}/prospectus"

# Used when the GitHub contents API is unavailable (offline, rate limited, ...).
KNOWN_FILES = [
    "ar_prospectus.csv",
    "ce_prospectus.csv",
    "cpe_prospectus.csv",
    "ece_prospectus.csv",
    "ee_prospectus.csv",
    "id_prospectus.csv",
    "it_prospectus.csv",
    "me_prospectus.csv",
]


def list_remote_files(timeout: int = 20) -> list[str]:
    """Return the prospectus CSV filenames available in the repository."""
    try:
        response = requests.get(
            CONTENTS_API,
            params={"ref": REPO_REF},
            headers={"User-Agent": "myunc-scraper"},
            timeout=timeout,
        )
        response.raise_for_status()
        entries = response.json()
        names = sorted(
            entry["name"]
            for entry in entries
            if entry.get("type") == "file" and entry.get("name", "").endswith(".csv")
        )
        if names:
            return names
    except Exception as e:
        print(f"Warning: could not list prospectus files on GitHub ({e}).")
        print("Falling back to the known prospectus file list.")
    return KNOWN_FILES


def download_prospectus(dest: Path | str = PROSPECTUS_DIR, timeout: int = 30) -> list[Path]:
    """Download prospectus CSVs into *dest*, overwriting existing copies."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)

    files = list_remote_files(timeout=timeout)
    print(f"Downloading {len(files)} prospectus file(s) from {REPO_OWNER}/{REPO_NAME} into {dest}...")

    downloaded: list[Path] = []
    for name in files:
        url = f"{RAW_BASE}/{name}"
        target = dest / name
        try:
            response = requests.get(url, headers={"User-Agent": "myunc-scraper"}, timeout=timeout)
            response.raise_for_status()
            target.write_bytes(response.content)
            downloaded.append(target)
            print(f"  ✓ {name}")
        except Exception as e:
            print(f"  ✗ {name}: {e}")

    if downloaded:
        print(f"Downloaded {len(downloaded)} prospectus file(s) to {dest}")
    else:
        print("No prospectus files were downloaded.")
    return downloaded
