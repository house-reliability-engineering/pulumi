"""Testing `pulumi_state_splitter.fs`."""

import typeguard

with typeguard.install_import_hook("pulumi_state_splitter"):
    import pulumi_state_splitter.fs

from . import util


class TestStateFileFilesystem(util.TmpDirTest):
    """Testing `pulumi_state_splitter.fs`."""

    def test_rmdir_if_empty_empty(self):
        """Testing successful removal of an empty directory."""
        pulumi_state_splitter.fs.rmdir_if_empty(self._tmp_dir)
        self.assertFalse(self._tmp_dir.exists())

    def test_rmdir_if_empty_nonempty(self):
        """Testing skipping of removal of a non-empty directory."""
        filename = self._tmp_dir / "foo.txt"
        filename.touch()
        pulumi_state_splitter.fs.rmdir_if_empty(self._tmp_dir)
        self.assertTrue(filename.exists())
        self.assertTrue(self._tmp_dir.exists())

    def test_rmdir_if_empty_fail(self):
        """Testing error handling."""
        with self.assertRaises(FileNotFoundError):
            pulumi_state_splitter.fs.rmdir_if_empty(self._tmp_dir / "nonexistant")

    def test_remove_empty_dirs(self):
        """Testing removal of empty directories only."""
        (self._tmp_dir / "empty" / "nested").mkdir(parents=True)
        (self._tmp_dir / "full" / "empty").mkdir(parents=True)
        (self._tmp_dir / "full" / "foo.txt").touch()
        pulumi_state_splitter.fs.remove_empty_dirs(self._tmp_dir)
        self.assertEqual(
            util.Directory.load(self._tmp_dir),
            {"full": {"foo.txt": ""}},
        )

    def test_remove_empty_dirs_nonexistent(self):
        """Testing that a missing directory is not an error."""
        pulumi_state_splitter.fs.remove_empty_dirs(self._tmp_dir / "nonexistent")
        self.assertTrue(self._tmp_dir.exists())
