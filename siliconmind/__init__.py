"""Reproducible VLSI macro placement experiments."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("siliconmind")
except PackageNotFoundError:
    __version__ = "uninstalled"
