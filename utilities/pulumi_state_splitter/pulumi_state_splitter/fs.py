"""Filesystem operations."""

import errno
import pathlib


def path_with_suffix(path: pathlib.Path, suffix: str) -> pathlib.Path:
    """Appends a suffix to a path.

    Unlike `pathlib.Path.with_suffix`, it does not replace an existing suffix,
    so it is safe for names containing dots.
    """
    return path.with_name(f"{path.name}{suffix}")


def rmdir_if_empty(path: pathlib.Path):
    """Removes a directory if it is empty."""
    try:
        path.rmdir()
    except OSError as e:
        if e.errno != errno.ENOTEMPTY:
            raise
