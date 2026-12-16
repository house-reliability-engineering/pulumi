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

    def _clean_up(self, stacks_names, *directories):
        for directory in directories:
            directory.save(self._tmp_dir)
        pulumi_state_splitter.state_file.StateFile.clean_up(self._tmp_dir, stacks_names)
        return util.Directory.load(self._tmp_dir)

    @parameterized.parameterized.expand([[None], [[data.PROJECT1_STACK2]]])
    def test_deleted(self, stacks_names):
        """Testing that everything is removed after a deleted stack."""
        leftovers = data.deleted_stack_leftovers()
        got = self._clean_up(
            stacks_names, data.multi_stack_unsplit_deleted().merge(leftovers)
        )
        # Pulumi metadata stays, as there are other stacks
        want = data.multi_stack_unsplit_deleted().merge(
            {
                ".pulumi": {
                    name: leftovers[".pulumi"][name]
                    for name in ("meta.yaml", "meta.yaml.attrs")
                }
            }
        )
        self.assertEqual(got, want)

    def test_deleted_only(self):
        """Testing that `.pulumi` is removed if only a deleted stack was there."""
        self.assertEqual(self._clean_up(None, data.deleted_stack_leftovers()), {})

    def test_no_pulumi_dir(self):
        """Testing that a missing `.pulumi` directory is not an error."""
        self.assertEqual(self._clean_up(None), {})

    def test_only_empty_dirs(self):
        """Testing cleaning up after `pulumi stack rm --remove-backups`."""

        def dirs_only(directory):
            return {
                name: dirs_only(contents)
                for name, contents in directory.items()
                if isinstance(contents, dict)
            }

        want = data.multi_stack_unsplit_deleted()
        got = self._clean_up(
            None, want.merge(dirs_only(data.deleted_stack_leftovers()))
        )
        self.assertEqual(got, want)

    @parameterized.parameterized.expand([[""], [".gz"], [".zst"]])
    def test_existing(self, compression_suffix):
        """Testing that files of an existing stack are preserved."""
        state = data.multi_stack_unsplit()[".pulumi"]["stacks"]["test-project-1"][
            "test-stack-2.json"
        ]
        directory = data.multi_stack_unsplit_deleted().merge(
            {
                ".pulumi": {
                    "stacks": {
                        "test-project-1": {
                            f"test-stack-2.json{compression_suffix}": state,
                        },
                    },
                },
            }
        )
        got = self._clean_up(None, directory.merge(data.deleted_stack_leftovers()))
        want = directory.merge(data.deleted_stack_leftovers(empty_dirs=False))
        self.assertEqual(got, want)

    def test_not_selected(self):
        """Testing that files of not selected stacks are preserved."""
        directory = data.multi_stack_unsplit_deleted()
        got = self._clean_up(
            [data.PROJECT1_STACK1], directory.merge(data.deleted_stack_leftovers())
        )
        want = directory.merge(data.deleted_stack_leftovers(empty_dirs=False))
        self.assertEqual(got, want)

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
