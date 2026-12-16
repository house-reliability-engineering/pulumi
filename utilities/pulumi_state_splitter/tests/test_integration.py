"""Integration tests with Pulumi."""

import itertools
import os
import subprocess
import unittest
import unittest.mock

import click.testing
import parameterized
import pulumi
import pulumi_command
import typeguard
import yaml

from . import util

with typeguard.install_import_hook("pulumi_state_splitter"):
    import pulumi_state_splitter
    import pulumi_state_splitter.state_file
    import pulumi_state_splitter.stored_state


@unittest.mock.patch.dict(os.environ, PULUMI_CONFIG_PASSPHRASE="very secret")
class TestPulumiIntegration(util.TmpDirTest):
    """Pulumi integration tests."""

    _PROJECT_NAME = "test-project"

    def setUp(self):
        super().setUp()
        self._workspace_options = pulumi.automation.LocalWorkspaceOptions(
            project_settings=pulumi.automation.ProjectSettings(
                backend=pulumi.automation.ProjectBackend(f"file://{self._tmp_dir}"),
                name=self._PROJECT_NAME,
                runtime="python",
            ),
        )

    def _create_stack(self, name, program):
        return pulumi.automation.create_stack(
            program=program,
            project_name=self._PROJECT_NAME,
            stack_name=name,
            opts=self._workspace_options,
        )

    def _check_outputs(self, stack_name, want):
        path = self._tmp_dir / self._PROJECT_NAME / stack_name / "outputs.yaml"
        with path.open() as f:
            got = yaml.load(f, yaml.Loader)
        self.assertEqual(got, want)

    def test_pulumi_smoke(self):
        """A basic Pulumi smoke test."""
        stack = self._create_stack("test-stack", lambda: None)
        state_file = pulumi_state_splitter.state_file.StateFile(
            backend_dir=self._tmp_dir,
            stack_name=pulumi_state_splitter.stored_state.StackName(
                project=self._PROJECT_NAME,
                stack=stack.name,
            ),
        )
        state_file.load()
        self.assertEqual(
            state_file.state.checkpoint.stack,
            f"organization/{self._PROJECT_NAME}/{stack.name}",
        )

    def test_single_program(self):
        """Pulumi integration test with one Pulumi program."""

        test_string = "test string 1"

        class Counts:  # pylint: disable=too-few-public-methods
            """How many resources to create."""

            nestor = 10
            intermediate = 10
            infant = 10
            ref = 10
            deep = 10

        def pulumi_program():
            nestors = [
                pulumi_command.local.Command(
                    f"nestor-{i}",
                    create="true",
                )
                for i in range(Counts.nestor)
            ]

            intermediates = [
                pulumi_command.local.Command(
                    f"intermediate-{i}",
                    create=f"echo {test_string}",
                    opts=pulumi.ResourceOptions(parent=nestors[i // 3]),
                )
                for i in range(Counts.intermediate)
            ]

            for i in range(Counts.infant):
                pulumi_command.local.Command(
                    f"infant-{i}",
                    create="true",
                    opts=pulumi.ResourceOptions(parent=intermediates[i // 3]),
                )
            for i in range(Counts.ref):
                pulumi_command.local.Command(
                    f"ref-{i}",
                    create="cat",
                    stdin=intermediates[i // 3 + 1].stdout,
                    opts=pulumi.ResourceOptions(parent=nestors[i // 3 + 1]),
                )

            parent = intermediates[-1]
            ref = intermediates[-2]
            for i in range(Counts.deep):
                parent = pulumi_command.local.Command(
                    f"deep-child-{i}",
                    create="true",
                    opts=pulumi.ResourceOptions(parent=parent),
                )
                ref = pulumi_command.local.Command(
                    f"deep-ref-{i}",
                    create="cat",
                    stdin=ref.stdout,
                    opts=pulumi.ResourceOptions(parent=parent),
                )

            pulumi.export("test-output", ref.stdout)

        stack_name = pulumi_state_splitter.stored_state.StackName(
            project=self._PROJECT_NAME,
            stack="test-stack",
        )

        unsplitter = pulumi_state_splitter.split.Unsplitter(
            backend_dir=self._tmp_dir,
            stacks_names=[stack_name],
        )

        with unsplitter:
            stack = self._create_stack(stack_name.stack, pulumi_program)

        resource_count = (
            1  # the provider
            + Counts.nestor
            + Counts.intermediate
            + Counts.infant
            + Counts.ref
            + 2 * Counts.deep
        )

        with unsplitter:
            summary = stack.up().summary

        self.assertEqual(summary.result, "succeeded")
        self.assertEqual(
            summary.resource_changes,
            {"create": resource_count},
        )

        self._check_outputs(stack.name, {"test-output": test_string})

        with unsplitter:
            summary = stack.up().summary

        self.assertEqual(summary.result, "succeeded")
        self.assertEqual(
            summary.resource_changes,
            {"same": resource_count},
        )

        test_string = "test string 2"
        with unsplitter:
            summary = stack.up().summary
        self.assertEqual(summary.result, "succeeded")
        changed_count = Counts.intermediate + Counts.ref + Counts.deep
        self.assertEqual(
            summary.resource_changes,
            {
                "same": resource_count - changed_count,
                "update": changed_count,
            },
        )

        self._check_outputs(stack.name, {"test-output": test_string})

        self.assertFalse((self._tmp_dir / ".pulumi").exists())

        with unsplitter:
            summary = stack.destroy().summary
        self.assertEqual(summary.result, "succeeded")
        self.assertEqual(
            summary.resource_changes,
            {"delete": resource_count},
        )

    @parameterized.parameterized.expand([[False], [True]])
    def test_stack_reference(self, outputs):
        """Pulumi integration test with a stack reference."""

        test_string = "test string 1"

        def pulumi_program_with_output():
            pulumi.export("test-output", test_string)

        output_unsplitter = pulumi_state_splitter.split.Unsplitter(
            backend_dir=self._tmp_dir,
            stacks_names=None,
        )

        with output_unsplitter:
            stack_with_output = self._create_stack(
                "with-output", pulumi_program_with_output
            )

        with output_unsplitter:
            summary = stack_with_output.up().summary
        self.assertEqual(summary.result, "succeeded")
        self.assertEqual(
            summary.resource_changes,
            {"create": 1},
        )

        self._check_outputs(stack_with_output.name, {"test-output": test_string})

        reference_name = pulumi_state_splitter.stored_state.StackName(
            project=self._PROJECT_NAME,
            stack="with-reference",
        )

        reference_unsplitter = pulumi_state_splitter.split.Unsplitter(
            backend_dir=self._tmp_dir,
            stacks_names=[reference_name] if outputs else None,
            outputs=outputs,
        )

        def pulumi_program_with_reference():
            reference = pulumi.StackReference(
                f"organization/{self._PROJECT_NAME}/with-output"
            )
            pulumi.export(
                "test-ref-output",
                reference.require_output("test-output"),
            )

        with reference_unsplitter:
            stack_with_reference = self._create_stack(
                reference_name.stack,
                pulumi_program_with_reference,
            )

        with reference_unsplitter:
            summary = stack_with_reference.up().summary

        self.assertEqual(summary.result, "succeeded")
        self.assertEqual(
            summary.resource_changes,
            {"create": 1},
        )

        self._check_outputs(stack_with_reference.name, {"test-ref-output": test_string})

        test_string = "test string 2"
        with output_unsplitter:
            summary = stack_with_output.up().summary
        self.assertEqual(summary.result, "succeeded")
        self.assertEqual(
            summary.resource_changes,
            {
                "same": 1,
            },
        )

        self._check_outputs(stack_with_output.name, {"test-output": test_string})

        with reference_unsplitter:
            summary = stack_with_reference.up().summary
        self.assertEqual(summary.result, "succeeded")
        self.assertEqual(
            summary.resource_changes,
            {
                "read": 1,
                "same": 1,
            },
        )

        self._check_outputs(stack_with_reference.name, {"test-ref-output": test_string})

        self.assertFalse((self._tmp_dir / ".pulumi").exists())

    @parameterized.parameterized.expand([[False], [True]])
    def test_unititialized_outputs(self, outputs):
        """Test that we support unsplitting with uninitialized stacks."""

        def bare_pulumi_program():
            pass

        unsplitter_all = pulumi_state_splitter.split.Unsplitter(
            backend_dir=self._tmp_dir,
            stacks_names=None,
        )

        with unsplitter_all:
            self._create_stack("bare-1", bare_pulumi_program)

        second_name = pulumi_state_splitter.stored_state.StackName(
            project=self._PROJECT_NAME,
            stack="bare-2",
        )

        unsplitter_second = pulumi_state_splitter.split.Unsplitter(
            backend_dir=self._tmp_dir,
            stacks_names=[second_name] if outputs else None,
            outputs=outputs,
        )

        with unsplitter_second:
            second_stack = self._create_stack(
                second_name.stack,
                bare_pulumi_program,
            )

        with unsplitter_second:
            summary = second_stack.up().summary

        self.assertEqual(summary.result, "succeeded")
        self.assertEqual(
            summary.resource_changes,
            {"create": 1},
        )

    def test_state_v4(self):
        """Pulumi integration test with features requiring state version 4."""

        def pulumi_program():
            # Names chosen so that sorting by URN only would put
            # the dependents before the resources they refer to.
            target = pulumi_command.local.Command("z-target", create="true")
            pulumi_command.local.Command(
                "b-replaced-with",
                create="true",
                opts=pulumi.ResourceOptions(replace_with=[target]),
            )
            pulumi_command.local.Command(
                "a-deleted-with",
                create="true",
                opts=pulumi.ResourceOptions(deleted_with=target),
            )

        stack_name = pulumi_state_splitter.stored_state.StackName(
            project=self._PROJECT_NAME,
            stack="test-stack",
        )
        stack_dir = self._tmp_dir / str(stack_name)

        unsplitter = pulumi_state_splitter.split.Unsplitter(
            backend_dir=self._tmp_dir,
            stacks_names=[stack_name],
        )

        def check_state(features):
            with (stack_dir / "state.yaml").open() as f:
                state = yaml.load(f, yaml.Loader)
            self.assertEqual(state["version"], 4)
            self.assertEqual(state["features"], features)

        with unsplitter:
            stack = self._create_stack(stack_name.stack, pulumi_program)

        with unsplitter:
            stack.up()
        check_state(["replaceWith"])

        with unsplitter:
            subprocess.run(
                [
                    "pulumi",
                    "state",
                    "taint",
                    f"urn:pulumi:{stack_name.stack}::{stack_name.project}::"
                    "command:local:Command::z-target",
                    "--stack",
                    f"{stack_name.ORGANIZATION}/{stack_name}",
                    "--yes",
                ],
                check=True,
                env={**os.environ, "PULUMI_BACKEND_URL": f"file://{self._tmp_dir}"},
                stdout=subprocess.DEVNULL,
            )
        check_state(["replaceWith", "taint"])

        with unsplitter:
            summary = stack.up().summary
        self.assertEqual(
            summary.resource_changes,
            # the stack and a-deleted-with stay,
            # z-target is tainted and b-replaced-with follows it
            {"same": 2, "replace": 2},
        )
        check_state(["replaceWith"])

        with unsplitter:
            summary = stack.destroy().summary
        self.assertEqual(summary.result, "succeeded")

    def _cli_run(self, *args):
        result = click.testing.CliRunner().invoke(
            pulumi_state_splitter.cli,
            ["--backend-directory", str(self._tmp_dir), *args],
            catch_exceptions=False,
        )
        self.assertEqual(result.exit_code, 0, result.output)

    @parameterized.parameterized.expand(
        itertools.product([False, True], [False, True], [False, True])
    )
    def test_deleted_stack(self, select_stack, remove_backups, use_run):
        """Test that we clean up after a stack deleted by Pulumi."""
        stack_args = (
            ["--stack", f"{self._PROJECT_NAME}/deleted"] if select_stack else []
        )
        for name in "deleted", "kept":
            self._create_stack(name, lambda: None).up()
        self._cli_run("split")
        self.assertFalse((self._tmp_dir / ".pulumi").exists())
        kept = util.Directory.load(self._tmp_dir / self._PROJECT_NAME / "kept")

        command = [
            "pulumi",
            "stack",
            "rm",
            "--yes",
            "--force",
            *(["--remove-backups"] if remove_backups else []),
            f"organization/{self._PROJECT_NAME}/deleted",
        ]
        with unittest.mock.patch.dict(
            os.environ, PULUMI_BACKEND_URL=f"file://{self._tmp_dir}"
        ):
            if use_run:
                self._cli_run("run", *stack_args, "--", *command)
            else:
                self._cli_run("unsplit", *stack_args)
                subprocess.run(command, check=True, capture_output=True)
                self._cli_run("split", *stack_args)

        self.assertEqual(
            util.Directory.load(self._tmp_dir),
            {self._PROJECT_NAME: {"kept": kept}},
        )
