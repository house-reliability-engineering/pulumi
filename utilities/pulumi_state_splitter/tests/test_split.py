"""Testing `pulumi_state_splitter.split`."""

import json
import pathlib
import unittest

import parameterized
import typeguard
import yaml

from . import data, util

with typeguard.install_import_hook("pulumi_state_splitter"):
    import pulumi_state_splitter.model
    import pulumi_state_splitter.split
    import pulumi_state_splitter.state_file


_TRIVIAL_MODEL = pulumi_state_splitter.model.State(
    checkpoint=pulumi_state_splitter.model.Checkpoint(stack="test-stack"),
    version=3,
)


def _delattr_if_exists(obj, name):
    if hasattr(obj, name):
        delattr(obj, name)


class TestStateDirPure(unittest.TestCase):
    """Testing `StateDir` without filesystem interactions."""

    def test_path(self):
        """Testing `StateDir.path`."""
        state_dir = pulumi_state_splitter.split.StateDir(
            backend_dir=pathlib.Path("var/tmp"),
            stack_name=data.STACK_NAME,
        )
        self.assertEqual(
            state_dir.path,
            pathlib.Path("var/tmp/test-project/test-stack"),
        )

    def test_from_state_file(self):
        """Testing `StateDir.from_state_file`."""
        state_file = pulumi_state_splitter.state_file.StateFile(
            backend_dir=pathlib.Path("var/tmp"),
            stack_name=data.STACK_NAME,
            state=_TRIVIAL_MODEL,
        )
        state_dir = pulumi_state_splitter.split.StateDir.from_state_file(state_file)
        self.assertEqual(
            state_dir.backend_dir,
            state_file.backend_dir,
        )
        self.assertEqual(
            state_dir.stack_name,
            state_file.stack_name,
        )
        self.assertEqual(
            state_dir.state,
            state_file.state,
        )

    def test_to_state_file(self):
        """Testing `StateDir.to_state_file`."""
        state_dir = pulumi_state_splitter.split.StateDir(
            backend_dir=pathlib.Path("var/tmp"),
            stack_name=data.STACK_NAME,
            state=_TRIVIAL_MODEL,
        )
        state_file = pulumi_state_splitter.split.StateDir.to_state_file(state_dir)
        self.assertEqual(
            state_file.backend_dir,
            state_dir.backend_dir,
        )
        self.assertEqual(
            state_file.stack_name,
            state_dir.stack_name,
        )
        self.assertEqual(
            state_file.state,
            state_dir.state,
        )

    def test_resource_subpath_basic(self):
        """Testing `StateDir.resource_subpath` with a simple case."""
        resource = pulumi_state_splitter.model.Resource(
            type="foo",
            urn="resource_1",
        )
        got = pulumi_state_splitter.split.StateDir.resource_subpath(resource)
        want = pathlib.Path("foo/resource_1.yaml")
        self.assertEqual(got, want)

    def test_resource_subpath_parents(self):
        """Testing `StateDir.resource_subpath` with parents."""
        parent = pulumi_state_splitter.model.Resource(
            type="foo",
            urn="parent",
        )
        child = pulumi_state_splitter.model.Resource(
            type="bar",
            urn="child",
            parent=parent.urn,
            parent_resource=parent,
        )
        grandchild = pulumi_state_splitter.model.Resource(
            type="baz:acme",
            urn="grandchild",
            parent=child.urn,
            parent_resource=child,
        )
        got = pulumi_state_splitter.split.StateDir.resource_subpath(child)
        want = pathlib.Path("foo/parent/bar/child.yaml")
        self.assertEqual(got, want)

        got = pulumi_state_splitter.split.StateDir.resource_subpath(grandchild)
        want = pathlib.Path("foo/parent/bar/child/baz-acme/grandchild.yaml")
        self.assertEqual(got, want)


class TestStateDirFilesystem(util.TmpDirTest):
    """Testing `StateDir` with filesystem interactions"""

    _TRIVIAL_DIRECTORY = util.Directory(
        {
            "test-project": {
                "test-stack": {
                    "state.yaml": yaml.dump(
                        {
                            "checkpoint": {"stack": "test-stack"},
                            "version": 3,
                        }
                    ),
                },
            },
        }
    )

    _STACK_STATE = data.stack_state()
    _RESOURCES = _STACK_STATE["checkpoint"]["latest"].pop("resources")
    for r in _RESOURCES:
        r.pop("sourcePosition", None)
    _RESOURCES[1].pop("outputs")
    _RESOURCES[4]["dependencies"].sort()
    _DIRECTORY = util.Directory(
        {
            "test-project": {
                "test-stack": {
                    "pulumi-providers-command": {
                        "default_0_9_2.yaml": yaml.dump(_RESOURCES[0]),
                    },
                    "command-local-Command": {
                        "cat1.yaml": yaml.dump(_RESOURCES[2]),
                        "cat2.yaml": yaml.dump(_RESOURCES[4]),
                        "true.yaml": yaml.dump(_RESOURCES[3]),
                    },
                    "outputs.yaml": yaml.dump({"test-output": "test string"}),
                    "pulumi-pulumi-Stack": {
                        "test-project-test-stack.yaml": yaml.dump(_RESOURCES[1]),
                    },
                    "state.yaml": yaml.dump(_STACK_STATE),
                },
            },
        }
    )

    @parameterized.parameterized.expand(
        (
            (
                stacks_names,
                outputs,
                data.MULTI_STACK_NAMES if outputs else want,
            )
            for stacks_names, want in data.FOUND_STACKS_NAMES.items()
            for outputs in (False, True)
        )
    )
    def test_find(self, stacks_names, outputs, want):
        """Testing `StateDir.find`."""
        data.multi_stack_split().save(self._tmp_dir)
        self.assertCountEqual(
            [
                s.stack_name
                for s in pulumi_state_splitter.split.StateDir.find(
                    self._tmp_dir,
                    stacks_names,
                    outputs,
                )
            ],
            want,
        )

    def test_load_trivial(self):
        """Testing `StateDir.load` with a trivial stack."""
        state_dir = pulumi_state_splitter.split.StateDir(
            backend_dir=self._tmp_dir,
            stack_name=data.STACK_NAME,
        )

        self._TRIVIAL_DIRECTORY.save(self._tmp_dir)

        state_dir.load()

        self.assertEqual(
            state_dir.state.model_dump(),
            _TRIVIAL_MODEL.model_dump(),
        )

    def test_load(self):
        """Testing `StateDir.load` with a more complex stack."""
        state_dir = pulumi_state_splitter.split.StateDir(
            backend_dir=self._tmp_dir,
            stack_name=data.STACK_NAME,
        )

        self._DIRECTORY.save(self._tmp_dir)

        state_dir.load()

        want = data.stack_model()

        for state in state_dir.state, want:
            state.checkpoint.latest.resources.sort(key=util.resource_key)
            for resource in state.checkpoint.latest.resources:
                _delattr_if_exists(resource, "sourcePosition")
                resource.dependencies.sort()

        self.assertEqual(
            state_dir.state,
            want,
        )

    def test_state_v4_round_trip(self):
        """Testing that splitting and unsplitting preserves a version 4 state."""
        state = data.stack_state()
        resources = state["checkpoint"]["latest"]["resources"]
        for resource in resources:
            resource.pop("sourcePosition", None)
        resources[4]["dependencies"].sort()
        resources[3].update(
            refreshBeforeUpdate=True,
            resourceHooks={"beforeCreate": ["test-hook"]},
            taint=True,
        )
        resources[4]["replaceWith"] = [resources[3]["urn"]]
        state.update(
            features=["hooks", "refreshBeforeUpdate", "replaceWith", "taint"],
            version=4,
        )

        state_file = pulumi_state_splitter.state_file.StateFile(
            backend_dir=self._tmp_dir,
            stack_name=data.STACK_NAME,
        )
        state_file.path.parent.mkdir(parents=True)
        state_file.path.write_text(json.dumps(state))
        state_file.load()
        pulumi_state_splitter.split.StateDir.split_state_file(state_file)
        self.assertFalse(state_file.path.exists())

        state_dir = pulumi_state_splitter.split.StateDir(
            backend_dir=self._tmp_dir,
            stack_name=data.STACK_NAME,
        )
        state_dir.load()
        state_dir.unsplit()

        self.assertEqual(json.loads(state_file.path.read_text()), state)

    def test_load_outputs_only(self):
        """Testing that `StateDir.load` minimizes filesystem operations."""
        state_dir = pulumi_state_splitter.split.StateDir(
            backend_dir=self._tmp_dir,
            stack_name=data.STACK_NAME,
            outputs_only=True,
        )

        self._DIRECTORY.save(self._tmp_dir)

        mock = unittest.mock.Mock(wraps=yaml.load)
        with unittest.mock.patch(
            "yaml.load",
            new=mock,
        ):
            state_dir.load()
            self.assertEqual(
                mock.call_count,
                # state.yaml, outputs.yaml and stack resource file
                3,
            )

    def test_remove(self):
        """Testing `StateDir.remove`."""
        state_dir = pulumi_state_splitter.split.StateDir(
            backend_dir=self._tmp_dir,
            stack_name=data.STACK_NAME,
        )

        self._DIRECTORY.save(self._tmp_dir)

        state_dir.load()
        state_dir.remove()
        self.assertFalse(state_dir.path.exists())

    def test_remove_not_too_much(self):
        """Testing that `StateDir.remove` does not remove other files."""
        state_dir = pulumi_state_splitter.split.StateDir(
            backend_dir=self._tmp_dir,
            stack_name=data.STACK_NAME,
        )

        directory = util.Directory(
            {
                "test-project": {
                    "test-stack": {
                        **self._DIRECTORY["test-project"]["test-stack"],
                        "extra.txt": "hello",
                    },
                },
            }
        )

        directory.save(self._tmp_dir)

        state_dir.load()
        state_dir.remove()
        self.assertFalse((state_dir.path / "state.yaml").exists())
        self.assertTrue((state_dir.path / "extra.txt").exists())

    def test_save_trivial(self):
        """Testing `StateDir.save` with a trivial stack."""
        state_dir = pulumi_state_splitter.split.StateDir(
            backend_dir=self._tmp_dir,
            stack_name=data.STACK_NAME,
            state=_TRIVIAL_MODEL,
        )

        state_dir.save()

        got = util.Directory.load(self._tmp_dir)
        self._TRIVIAL_DIRECTORY.compare(got, self)

    def test_save(self):
        """Testing `StateDir.save` with a more complex stack."""
        state_dir = pulumi_state_splitter.split.StateDir(
            backend_dir=self._tmp_dir,
            stack_name=data.STACK_NAME,
            state=data.stack_model(),
        )

        state_dir.save()

        got = util.Directory.load(self._tmp_dir)

        self._DIRECTORY.compare(got, self)

    def test_save_no_outputs(self):
        """Testing `StateDir.save` with no stack outputs."""
        state = pulumi_state_splitter.model.State(
            checkpoint=pulumi_state_splitter.model.Checkpoint(
                latest=pulumi_state_splitter.model.Latest(
                    resources=[
                        pulumi_state_splitter.model.Resource(
                            type="pulumi:pulumi:Stack",
                            urn=(
                                "urn:pulumi:test-stack::test-project"
                                "::pulumi:pulumi:Stack::test-project-test-stack"
                            ),
                        ),
                    ],
                ),
                stack=f"organization/{data.STACK_NAME}",
            ),
            version=3,
        )
        state_dir = pulumi_state_splitter.split.StateDir(
            backend_dir=self._tmp_dir,
            stack_name=data.STACK_NAME,
            state=state,
        )

        state_dir.save()
        self.assertEqual(
            (self._tmp_dir / str(data.STACK_NAME) / "outputs.yaml").read_text().strip(),
            "{}",
        )

    def test_split_state_file(self):
        """Testing `StateDir.split_state_file`."""
        input_ = data.multi_stack_unsplit()
        input_.save(self._tmp_dir)
        state_file = pulumi_state_splitter.state_file.StateFile(
            backend_dir=self._tmp_dir,
            stack_name=data.MULTI_STACK_NAMES[0],
        )
        state_file.load()
        pulumi_state_splitter.split.StateDir.split_state_file(state_file)
        got = util.Directory.load(self._tmp_dir)
        want = input_

        # only one of the stacks should be processed
        want[".pulumi"]["stacks"]["test-project-1"].pop("test-stack-1.json")
        want["test-project-1"] = {
            "test-stack-1": data.multi_stack_split()["test-project-1"]["test-stack-1"]
        }
        want.compare(got, self)

    def test_unsplit_state(self):
        """Testing `StateDir.unsplit`."""
        input_ = data.multi_stack_split()
        input_.save(self._tmp_dir)
        state_dir = pulumi_state_splitter.split.StateDir(
            backend_dir=self._tmp_dir,
            stack_name=data.MULTI_STACK_NAMES[0],
        )
        state_dir.load()
        state_dir.unsplit()
        got = util.Directory.load(self._tmp_dir)
        want = data.multi_stack_unsplit()
        want = input_
        # only one of the stacks should be processed
        want["test-project-1"].pop("test-stack-1")
        want[".pulumi"] = {
            "stacks": {
                "test-project-1": {
                    "test-stack-1.json": data.multi_stack_unsplit()[".pulumi"][
                        "stacks"
                    ]["test-project-1"]["test-stack-1.json"]
                }
            }
        }
        want.compare(got, self)


class TestUnsplitter(util.TmpDirTest):
    """Testing `Unsplitter`."""

    @parameterized.parameterized.expand(
        (
            [],
            [
                pulumi_state_splitter.stored_state.StackName.from_path(
                    "test-project-1/missing-stack"
                )
            ],
        )
    )
    def test_unsplitter_some_stacks(self, *extra):
        """Testing `Unsplitter` with specified stacks."""
        input_ = data.multi_stack_split()
        input_.save(self._tmp_dir)

        with pulumi_state_splitter.split.Unsplitter(
            backend_dir=self._tmp_dir,
            stacks_names=[
                *data.MULTI_STACK_NAMES[:2],
                *extra,
            ],
        ):
            got = util.Directory.load(self._tmp_dir)
            want = data.multi_stack_unsplit()
            want[".pulumi"]["stacks"].pop("test-project-2")
            want["test-project-2"] = input_["test-project-2"]
            want.compare(got, self)

        got = util.Directory.load(self._tmp_dir)
        input_.compare(got, self)

    def test_unsplitter_all_stacks(self):
        """Testing `Unsplitter` with all stacks."""
        input_ = data.multi_stack_split()
        input_.save(self._tmp_dir)

        with pulumi_state_splitter.split.Unsplitter(
            backend_dir=self._tmp_dir,
            stacks_names=None,
        ):
            got = util.Directory.load(self._tmp_dir)
            want = data.multi_stack_unsplit()
            want.compare(got, self)

        got = util.Directory.load(self._tmp_dir)
        input_.compare(got, self)

    def test_unsplitter_no_stacks(self):
        """Testing `Unsplitter` with no stacks."""
        input_ = data.multi_stack_split()
        input_.save(self._tmp_dir)

        with pulumi_state_splitter.split.Unsplitter(
            backend_dir=self._tmp_dir,
            stacks_names=[],
        ):
            got = util.Directory.load(self._tmp_dir)
            input_.compare(got, self)

        got = util.Directory.load(self._tmp_dir)
        input_.compare(got, self)

    def test_unsplitter_new(self):
        """Testing `Unsplitter` with a new stack added."""
        input_ = data.multi_stack_split()
        input_["test-project-1"].pop("test-stack-2")
        input_.save(self._tmp_dir)

        with pulumi_state_splitter.split.Unsplitter(
            backend_dir=self._tmp_dir,
            stacks_names=None,
        ):
            data.multi_stack_unsplit().save(self._tmp_dir)

        got = util.Directory.load(self._tmp_dir)
        data.multi_stack_split().compare(got, self)
