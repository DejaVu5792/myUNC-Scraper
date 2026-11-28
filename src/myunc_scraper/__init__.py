"""myUNC Scraper package."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("myunc-scraper")
except PackageNotFoundError:  # running from a checkout without installed metadata
    __version__ = "unknown"
