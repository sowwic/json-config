"""Package version, read from the installed distribution's metadata."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("sowwic-json-config")
except PackageNotFoundError:
    __version__ = "0.0.0"
