"""Testing `pulumi_state_splitter.state_file`."""

import json
import pathlib
import unittest

import parameterized
import typeguard

with typeguard.install_import_hook("pulumi_state_splitter"):
    import pulumi_state_splitter.model
    import pulumi_state_splitter.state_file
    import pulumi_state_splitter.stored_state

from . import data, util


class TestStateFilePure(unittest.TestCase):
    """Testing `pulumi_state_splitter.state_file` without filesystem interactions."""

    def test_sorted_resources_urns_only(self):
        """Testing sorting of resources without dependencies."""
        resources = [
            pulumi_state_splitter.model.Resource(
                type="foo",
                urn="resource_4",
            ),
            pulumi_state_splitter.model.Resource(
                type="foo",
                urn="resource_2",
            ),
            pulumi_state_splitter.model.Resource(
                type="foo",
                urn="resource_0",
            ),
            pulumi_state_splitter.model.Resource(
                type="foo",
                urn="resource_3",
            ),
            pulumi_state_splitter.model.Resource(
                type="foo",
                urn="resource_1",
            ),
        ]
        got = [
            resource.urn
            for resource in pulumi_state_splitter.state_file.sorted_resources(resources)
        ]
        want = [
            "resource_0",
            "resource_1",
            "resource_2",
            "resource_3",
            "resource_4",
        ]
        self.assertEqual(got, want)

    def test_sorted_resources_with_dependencies(self):
        """Testing sorting of the resources with dependencies."""
        got = [
            resource.urn
            for resource in pulumi_state_splitter.state_file.sorted_resources(
                data.resources().values()
            )
        ]
        want = [
            "resource_0",
            "resource_1",
            "urn:pulumi:test-stack::test-project::pulumi:providers:provider::default",
            "resource_3",
            "resource_2",
            "resource_4",
        ]
        self.assertEqual(got, want)

    def test_path(self):
        """Testing the `StateFile.path` property."""
        state_file = pulumi_state_splitter.state_file.StateFile(
            backend_dir=pathlib.Path("var/tmp"),
            stack_name=data.STACK_NAME,
        )
        self.assertEqual(
            state_file.path,
            pathlib.Path("var/tmp/.pulumi/stacks/test-project/test-stack.json"),
        )

    def test_path_dots(self):
        """Testing the `StateFile.path` property with dots in the stack name."""
        state_file = pulumi_state_splitter.state_file.StateFile(
            backend_dir=pathlib.Path("var/tmp"),
            stack_name=pulumi_state_splitter.stored_state.StackName(
                project="test-project",
                stack="v1.2",
            ),
        )
        self.assertEqual(
            state_file.path,
            pathlib.Path("var/tmp/.pulumi/stacks/test-project/v1.2.json"),
        )


class TestStateFileFilesystem(util.TmpDirTest):
    """Testing pulumi_state_splitter.state_file with filesystem interactions"""

    @parameterized.parameterized.expand(data.FOUND_STACKS_NAMES.items())
    def test_find(self, stacks_names, want):
        """Testing `StateFile.find`."""
        data.multi_stack_unsplit().save(self._tmp_dir)
        self.assertCountEqual(
            [
                s.stack_name
                for s in pulumi_state_splitter.state_file.StateFile.find(
                    self._tmp_dir,
                    stacks_names,
                )
            ],
            want,
        )

    def test_load(self):
        """Testing StateFile.load."""
        state_file = pulumi_state_splitter.state_file.StateFile(
            backend_dir=self._tmp_dir,
            stack_name=data.STACK_NAME,
        )

        directory = util.Directory(
            {
                ".pulumi": {
                    "stacks": {
                        "test-project": {
                            "test-stack.json": json.dumps(
                                data.stack_state(),
                                indent=4,
                            )
                        }
                    }
                }
            }
        )
        directory.save(self._tmp_dir)

        state_file.load()

        want = data.stack_model()

        for state in state_file.state, want:
            state.checkpoint.latest.resources.sort(key=util.resource_key)

        self.assertEqual(
            state_file.state,
            want,
        )

    def test_remove(self):
        """Testing StateFile.remove."""
        state_file = pulumi_state_splitter.state_file.StateFile(
            backend_dir=self._tmp_dir,
            stack_name=data.STACK_NAME,
        )

        state_file.path.parent.mkdir(parents=True)
        state_file.path.touch()
        self.assertTrue(state_file.path.is_file())
        state_file.remove()
        self.assertFalse(state_file.path.is_file())

    def test_save(self):
        """Testing StateFile.save."""
        state_file = pulumi_state_splitter.state_file.StateFile(
            backend_dir=self._tmp_dir,
            stack_name=data.STACK_NAME,
            state=data.stack_model(),
        )

        state_file.save()

        got = util.Directory.load(self._tmp_dir)
        stack = data.stack_state()
        for r in stack["checkpoint"]["latest"]["resources"]:
            r.pop("sourcePosition", None)
        want = util.Directory(
            {
                ".pulumi": {
                    "stacks": {
                        "test-project": {
                            "test-stack.json": json.dumps(
                                stack,
                                indent=4,
                            )
                        }
                    }
                }
            }
        )
        want.compare(got, self)


class TestStateFileCleanUp(util.TmpDirTest):
    """Testing `StateFile.clean_up`."""

    _NAME = pulumi_state_splitter.stored_state.StackName(
        project="project", stack="v1.2"
    )

    @staticmethod
    def _directory(**stacks):
        """Builds a backend with all the kinds of files Pulumi leaves."""
        return util.Directory(
            {
                ".pulumi": {
                    "meta.yaml": "version: 1",
                    "meta.yaml.attrs": "{}",
                    "stacks": {
                        "project": {
                            "v1.2.json.attrs": "{}",
                            "v1.2.json.bak": "{}",
                            "v1.2.json.bak.attrs": "{}",
                            **stacks,
                        },
                    },
                    "backups": {"project": {"v1.2": {"v1.2.123.json": "{}"}}},
                    "history": {"project": {"v1.2": {}}},
                    "locks": {"organization": {"project": {"v1.2": {}}}},
                },
            }
        )

    def _clean_up(self, stacks_names):
        pulumi_state_splitter.state_file.StateFile.clean_up(self._tmp_dir, stacks_names)
        return util.Directory.load(self._tmp_dir)

    @parameterized.parameterized.expand([[None], [[_NAME]]])
    def test_deleted(self, stacks_names):
        """Testing that everything is removed after a deleted stack."""
        self._directory().save(self._tmp_dir)
        self.assertEqual(self._clean_up(stacks_names), {})

    def test_no_pulumi_dir(self):
        """Testing that a missing `.pulumi` directory is not an error."""
        self.assertEqual(self._clean_up(None), {})

    def test_only_empty_dirs(self):
        """Testing cleaning up after `pulumi stack rm --remove-backups`."""
        directory = util.Directory(
            {
                ".pulumi": {
                    "meta.yaml": "version: 1",
                    "stacks": {"project": {}},
                    "backups": {"project": {"v1.2": {}}},
                },
            }
        )
        directory.save(self._tmp_dir)
        self.assertEqual(self._clean_up(None), {})

    @parameterized.parameterized.expand(
        [["v1.2.json"], ["v1.2.json.gz"], ["v1.2.json.zst"]]
    )
    def test_existing(self, filename):
        """Testing that files of an existing stack are preserved."""
        self._directory(**{filename: "{}"}).save(self._tmp_dir)
        got = self._clean_up(None)[".pulumi"]
        self.assertEqual(
            got["stacks"], self._directory(**{filename: "{}"})[".pulumi"]["stacks"]
        )
        self.assertEqual(got["backups"], self._directory()[".pulumi"]["backups"])
        self.assertIn("meta.yaml", got)

    def test_not_selected(self):
        """Testing that files of not selected stacks are preserved."""
        self._directory().save(self._tmp_dir)
        got = self._clean_up([data.STACK_NAME])[".pulumi"]
        want = self._directory()[".pulumi"]
        self.assertEqual(got["stacks"], want["stacks"])
        self.assertEqual(got["backups"], want["backups"])

    def test_legacy_layout(self):
        """Testing that we don't touch Pulumi's legacy layout (`stacks/<stack>.json`).

        We do not support it, but its backups must not be mistaken
        for deleted stacks:
        https://github.com/pulumi/pulumi/blob/v3.280.0/pkg/backend/diy/store.go#L320-L324
        """
        directory = util.Directory(
            {
                ".pulumi": {
                    "stacks": {"dev.json": "{}", "dev.json.bak": "{}"},
                    "backups": {"dev": {"dev.123.json": "{}"}},
                    "history": {"dev": {"dev-123.history.json": "{}"}},
                },
            }
        )
        directory.save(self._tmp_dir)
        self.assertEqual(self._clean_up(None), directory)
