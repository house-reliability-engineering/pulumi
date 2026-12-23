"""Filesystem operations."""

import errno
import pathlib


def rmdir_if_empty(path: pathlib.Path):
    """Removes a directory if it is empty."""
    try:
        path.rmdir()
    except OSError as e:
        if e.errno != errno.ENOTEMPTY:
            raise


def remove_empty_dirs(path: pathlib.Path):
    """Removes all empty directories in a tree, including its root."""
    for directory, _, _ in path.walk(top_down=False):
        rmdir_if_empty(directory)
