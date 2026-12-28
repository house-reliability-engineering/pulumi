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

    def test_sorted_resources_replace_with(self):
        """Testing that resources come after the ones they are replaced with."""
        got = [
            resource.urn
            for resource in pulumi_state_splitter.state_file.sorted_resources(
                [
                    pulumi_state_splitter.model.Resource(
                        type="foo",
                        urn="resource_0",
                        replaceWith=["resource_2", "resource_1"],
                    ),
                    pulumi_state_splitter.model.Resource(type="foo", urn="resource_1"),
                    pulumi_state_splitter.model.Resource(type="foo", urn="resource_2"),
                ]
            )
        ]
        self.assertEqual(got, ["resource_1", "resource_2", "resource_0"])

    def test_sorted_resources_deleted_with(self):
        """Testing that resources come after the ones they are deleted with."""
        got = [
            resource.urn
            for resource in pulumi_state_splitter.state_file.sorted_resources(
                [
                    pulumi_state_splitter.model.Resource(
                        type="foo",
                        urn="resource_0",
                        deletedWith="resource_1",
                    ),
                    pulumi_state_splitter.model.Resource(type="foo", urn="resource_1"),
                ]
            )
        ]
        self.assertEqual(got, ["resource_1", "resource_0"])

    def test_sorted_resources_property_dependencies(self):
        """Testing that resources come after their property dependencies."""
        got = [
            resource.urn
            for resource in pulumi_state_splitter.state_file.sorted_resources(
                [
                    pulumi_state_splitter.model.Resource(
                        type="foo",
                        urn="resource_0",
                        dependencies=["resource_1"],
                        propertyDependencies={
                            "a": None,
                            "b": ["resource_1", "resource_2"],
                        },
                    ),
                    pulumi_state_splitter.model.Resource(type="foo", urn="resource_1"),
                    pulumi_state_splitter.model.Resource(type="foo", urn="resource_2"),
                ]
            )
        ]
        self.assertEqual(got, ["resource_1", "resource_2", "resource_0"])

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

    def _find_deleted(self, directory, stacks_names=None):
        util.Directory(directory).save(self._tmp_dir)
        return [
            state_file.stack_name
            for state_file in pulumi_state_splitter.state_file.StateFile.find_deleted(
                self._tmp_dir,
                stacks_names,
            )
        ]

    @parameterized.parameterized.expand(
        [
            ["file", {"stacks": {"foo": {"v1.2.json.bak": ""}}}],
            ["directory", {"backups": {"foo": {"v1.2": {}}}}],
        ]
    )
    def test_find_deleted(self, _, pulumi_dir):
        """Testing that both leftover files and directories are found."""
        self.assertEqual(
            self._find_deleted({".pulumi": pulumi_dir}),
            [pulumi_state_splitter.stored_state.StackName(project="foo", stack="v1.2")],
        )

    @parameterized.parameterized.expand([[""], [".gz"], [".zst"]])
    def test_find_deleted_existing(self, compression_suffix):
        """Testing that existing stacks are not considered deleted."""
        self.assertEqual(
            self._find_deleted(
                {
                    ".pulumi": {
                        "stacks": {
                            "foo": {
                                f"bar.json{compression_suffix}": "",
                                "bar.json.bak": "",
                            }
                        },
                        "backups": {"foo": {"bar": {}}},
                    }
                }
            ),
            [],
        )

    @parameterized.parameterized.expand(
        [
            [[data.PROJECT1_STACK2], [data.PROJECT1_STACK2]],
            [[data.PROJECT1_STACK1], []],
            [[], []],
        ]
    )
    def test_find_deleted_selected(self, stacks_names, want):
        """Testing that only the selected deleted stacks are found."""
        self.assertEqual(
            self._find_deleted(data.deleted_stack_leftovers(), stacks_names),
            want,
        )

    def test_find_deleted_legacy_layout(self):
        """Testing that Pulumi's legacy layout is not mistaken for deleted stacks.

        The legacy layout has no project level, e.g. `stacks/<stack>.json`
        instead of `stacks/<project>/<stack>.json`:
        https://github.com/pulumi/pulumi/blob/v3.280.0/pkg/backend/diy/store_test.go#L28-L58
        """
        self.assertEqual(
            self._find_deleted(
                {
                    ".pulumi": {
                        "stacks": {"dev.json": "{}", "dev.json.bak": "{}"},
                        "backups": {"dev": {"dev.123.json": "{}"}},
                        "history": {"dev": {"dev-123.history.json": "{}"}},
                    }
                }
            ),
            [],
        )

    def test_find_deleted_no_pulumi_dir(self):
        """Testing `StateFile.find_deleted` without the `.pulumi` directory."""
        self.assertEqual(self._find_deleted({}), [])

    @parameterized.parameterized.expand([[None], [[data.PROJECT1_STACK2]]])
    def test_find_ignores_deleted(self, stacks_names):
        """Testing that `StateFile.find` does not return deleted stacks."""
        util.Directory(
            {".pulumi": {"stacks": {"test-project-1": {"test-stack-2.json.bak": ""}}}}
        ).save(self._tmp_dir)
        self.assertEqual(
            list(
                pulumi_state_splitter.state_file.StateFile.find(
                    self._tmp_dir, stacks_names
                )
            ),
            [],
        )

    @parameterized.parameterized.expand(
        [
            [None, data.pulumi_metadata()],
            [[data.PROJECT1_STACK2], data.pulumi_metadata()],
            [[data.PROJECT1_STACK1], data.deleted_stack_leftovers()],
        ]
    )
    def test_remove_deleted(self, stacks_names, want_leftovers):
        """Testing that only the selected deleted stacks are cleaned up."""
        existing = data.multi_stack_unsplit_deleted().merge(
            {".pulumi": {"backups": {"test-project-1": {"test-stack-1": {"foo": ""}}}}}
        )
        existing.merge(data.deleted_stack_leftovers()).save(self._tmp_dir)
        pulumi_state_splitter.state_file.StateFile.remove_deleted(
            self._tmp_dir,
            stacks_names,
        )
        existing.merge(want_leftovers).compare(
            util.Directory.load(self._tmp_dir),
            self,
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
