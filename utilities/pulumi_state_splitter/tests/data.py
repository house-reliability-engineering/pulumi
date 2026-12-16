"""Test data."""

import json
import pathlib

import typeguard

from . import util

with typeguard.install_import_hook("pulumi_state_splitter"):
    import pulumi_state_splitter.model
    import pulumi_state_splitter.stored_state

_DATA_DIR = pathlib.Path(__file__).parent / "data"


def resources():
    """Returns a test resource map."""
    provider_urn = (
        "urn:pulumi:test-stack::test-project::pulumi:providers:provider::default"
    )
    provider_id = "deadbeef-dead-beef-dead-beefdeadbeef"
    return util.resource_map(
        [
            pulumi_state_splitter.model.Resource(
                type="foo",
                urn="resource_4",
                dependencies=["resource_2"],
                parent="resource_1",
            ),
            pulumi_state_splitter.model.Resource(
                type="foo",
                urn="resource_2",
                dependencies=[
                    "resource_3",
                    "resource_1",
                ],
            ),
            pulumi_state_splitter.model.Resource(
                type="foo",
                urn="resource_3",
                dependencies=["resource_1"],
                provider=f"{provider_urn}::{provider_id}",
            ),
            pulumi_state_splitter.model.Resource(
                type="foo",
                outputs={"out": "val"},
                urn="resource_0",
            ),
            pulumi_state_splitter.model.Resource(
                type="foo",
                urn="resource_1",
            ),
            pulumi_state_splitter.model.Resource(
                type="provider",
                id=provider_id,
                urn=provider_urn,
            ),
        ]
    )


def multi_stack_split() -> util.Directory:
    """Loads the multi_stack_split data directory."""
    return util.Directory.load(_DATA_DIR / "multi_stack_split")


def multi_stack_unsplit() -> util.Directory:
    """Loads the multi_stack_unsplit data directory."""
    return util.Directory.load(_DATA_DIR / "multi_stack_unsplit")


def deleted_stack_leftovers() -> util.Directory:
    """Loads what `pulumi stack rm` leaves behind after `PROJECT1_STACK2`.

    Adds the empty directories Pulumi leaves as well, as git does not store them.
    """
    return util.Directory.load(_DATA_DIR / "deleted_stack_leftovers").merge(
        {
            ".pulumi": {
                "history": {"test-project-1": {"test-stack-2": {}}},
                "locks": {"organization": {"test-project-1": {"test-stack-2": {}}}},
            }
        }
    )


def pulumi_metadata() -> util.Directory:
    """The part of `deleted_stack_leftovers` which does not belong to any stack."""
    pulumi_dir = deleted_stack_leftovers()[".pulumi"]
    return util.Directory(
        {
            ".pulumi": {
                name: pulumi_dir[name] for name in ("meta.yaml", "meta.yaml.attrs")
            }
        }
    )


def multi_stack_unsplit_deleted() -> util.Directory:
    """`multi_stack_unsplit` after Pulumi deleted `PROJECT1_STACK2`."""
    directory = multi_stack_unsplit()
    del directory[".pulumi"]["stacks"]["test-project-1"]["test-stack-2.json"]
    return directory


def multi_stack_split_deleted() -> util.Directory:
    """`multi_stack_split` without `PROJECT1_STACK2`."""
    directory = multi_stack_split()
    del directory["test-project-1"]["test-stack-2"]
    return directory


def outputs_only(state_json: str) -> str:
    """Strips a state file contents of resources other than the stack itself."""
    state = json.loads(state_json)
    latest = state["checkpoint"]["latest"]
    latest["resources"] = [
        resource
        for resource in latest["resources"]
        if resource["type"]
        == pulumi_state_splitter.stored_state.StackName.ROOT_STACK_TYPE
    ]
    return json.dumps(state)


PROJECT1_STACK1 = pulumi_state_splitter.stored_state.StackName.from_path(
    "test-project-1/test-stack-1"
)
PROJECT1_STACK2 = pulumi_state_splitter.stored_state.StackName.from_path(
    "test-project-1/test-stack-2"
)
PROJECT2_STACK3 = pulumi_state_splitter.stored_state.StackName.from_path(
    "test-project-2/test-stack-3"
)
PROJECT2_STACK4 = pulumi_state_splitter.stored_state.StackName.from_path(
    "test-project-2/test-stack-4"
)

MULTI_STACK_NAMES = [
    PROJECT1_STACK1,
    PROJECT1_STACK2,
    PROJECT2_STACK3,
    PROJECT2_STACK4,
]

FOUND_STACKS_NAMES = {
    None: MULTI_STACK_NAMES,
    (_two := (PROJECT1_STACK1, PROJECT2_STACK3)): _two,
    (
        *_two,
        pulumi_state_splitter.stored_state.StackName(project="non", stack="existent"),
    ): _two,
}

STACK_NAME = pulumi_state_splitter.stored_state.StackName(
    project="test-project",
    stack="test-stack",
)


def stack_state():
    """Returns a test stack state."""
    stack_urn = "urn:pulumi:test-stack::test-project"
    provider_id = "7160bd4d-b7cb-4fdd-acd5-3a173fd01793"
    provider_urn = f"{stack_urn}::pulumi:providers:command::default_0_9_2"
    return {
        "checkpoint": {
            "latest": {
                "manifest": {
                    "magic": "deadbeef" * 8,
                    "time": "1970-01-01T00:12:34.0+00:00",
                    "version": "v3.99.0",
                },
                "resources": [
                    {
                        "created": "1970-01-01T00:12:37.0Z",
                        "custom": True,
                        "id": provider_id,
                        "inputs": {"version": "0.9.2"},
                        "modified": "1970-01-01T00:12:38.0Z",
                        "outputs": {"version": "0.9.2"},
                        "type": "pulumi:providers:command",
                        "urn": provider_urn,
                    },
                    {
                        "created": "1970-01-01T00:12:35.0Z",
                        "custom": False,
                        "modified": "1970-01-01T00:12:36.0Z",
                        "outputs": {"test-output": "test string"},
                        "sourcePosition": "project:///.../foo.py#1",
                        "type": "pulumi:pulumi:Stack",
                        "urn": stack_urn
                        + "::pulumi:pulumi:Stack::test-project-test-stack",
                    },
                    cat1 := {
                        "created": "1970-01-01T00:12:41.0Z",
                        "custom": True,
                        "modified": "1970-01-01T00:12:42.0Z",
                        "id": "cat1-deadbeef0",
                        "inputs": {
                            "create": "cat",
                            "stdin": "",
                        },
                        "outputs": {
                            "create": "cat",
                            "stderr": "",
                            "stdout": "",
                        },
                        "parent": stack_urn
                        + "::pulumi:pulumi:Stack::test-project-test-stack",
                        "propertyDependencies": {"create": None},
                        "provider": provider_urn
                        + "::7160bd4d-b7cb-4fdd-acd5-3a173fd01793",
                        "sourcePosition": "project:///.../foo.py#3",
                        "type": "command:local:Command",
                        "urn": f"{stack_urn}::command:local:Command::cat1",
                    },
                    true := {
                        "created": "1970-01-01T00:12:39.0Z",
                        "custom": True,
                        "modified": "1970-01-01T00:12:40.0Z",
                        "urn": f"{stack_urn}::command:local:Command::true",
                        "id": "true-15dde2980",
                        "inputs": {"create": "true"},
                        "outputs": {
                            "create": "true",
                            "stderr": "",
                            "stdout": "",
                        },
                        "parent": stack_urn
                        + "::pulumi:pulumi:Stack::test-project-test-stack",
                        "propertyDependencies": {"create": None},
                        "provider": f"{provider_urn}::{provider_id}",
                        "sourcePosition": "project:///.../foo.py#2",
                        "type": "command:local:Command",
                    },
                    {
                        "created": "1970-01-01T00:12:43.0Z",
                        "custom": True,
                        "dependencies": [
                            true["urn"],
                            cat1["urn"],
                        ],
                        "modified": "1970-01-01T00:12:44.0Z",
                        "id": "cat2-deabdeef2",
                        "inputs": {
                            "create": "cat",
                            "stdin": "",
                        },
                        "outputs": {
                            "create": "cat",
                            "stderr": "",
                            "stdout": "",
                        },
                        "parent": stack_urn
                        + "::pulumi:pulumi:Stack::test-project-test-stack",
                        "propertyDependencies": {
                            "create": None,
                            "stdin": [
                                true["urn"],
                                cat1["urn"],
                            ],
                        },
                        "provider": provider_urn
                        + "::7160bd4d-b7cb-4fdd-acd5-3a173fd01793",
                        "sourcePosition": "project:///.../foo.py#4",
                        "type": "command:local:Command",
                        "urn": f"{stack_urn}::command:local:Command::cat2",
                    },
                ],
                "secrets_providers": {
                    "state": {"salt": "v1:foo:v1:bar:baz"},
                    "type": "passphrase",
                },
            },
            "stack": "organization/test-project/test-stack",
        },
        "version": 3,
    }


def stack_model():
    """Returns a test stack model."""
    stack_urn = "urn:pulumi:test-stack::test-project"
    provider_urn = f"{stack_urn}::pulumi:providers:command::default_0_9_2"
    return pulumi_state_splitter.model.State(
        checkpoint=pulumi_state_splitter.model.Checkpoint(
            latest=pulumi_state_splitter.model.Latest(
                manifest={
                    "magic": "deadbeef" * 8,
                    "time": "1970-01-01T00:12:34.0+00:00",
                    "version": "v3.99.0",
                },
                resources=[
                    pulumi_state_splitter.model.Resource(
                        created="1970-01-01T00:12:37.0Z",
                        custom=True,
                        id="7160bd4d-b7cb-4fdd-acd5-3a173fd01793",
                        inputs={"version": "0.9.2"},
                        modified="1970-01-01T00:12:38.0Z",
                        outputs={"version": "0.9.2"},
                        type="pulumi:providers:command",
                        urn=provider_urn,
                    ),
                    parent := pulumi_state_splitter.model.Resource(
                        created="1970-01-01T00:12:35.0Z",
                        custom=False,
                        modified="1970-01-01T00:12:36.0Z",
                        outputs={
                            "test-output": "test string",
                        },
                        sourcePosition="project:///.../foo.py#1",
                        type="pulumi:pulumi:Stack",
                        urn=stack_urn
                        + "::pulumi:pulumi:Stack::test-project-test-stack",
                    ),
                    true := pulumi_state_splitter.model.Resource(
                        created="1970-01-01T00:12:39.0Z",
                        custom=True,
                        modified="1970-01-01T00:12:40.0Z",
                        id="true-15dde2980",
                        inputs={"create": "true"},
                        outputs={
                            "create": "true",
                            "stderr": "",
                            "stdout": "",
                        },
                        parent=stack_urn
                        + "::pulumi:pulumi:Stack::test-project-test-stack",
                        parent_resource=parent,
                        propertyDependencies={"create": None},
                        provider=provider_urn
                        + "::7160bd4d-b7cb-4fdd-acd5-3a173fd01793",
                        sourcePosition="project:///.../foo.py#2",
                        type="command:local:Command",
                        urn=f"{stack_urn}::command:local:Command::true",
                    ),
                    cat1 := pulumi_state_splitter.model.Resource(
                        created="1970-01-01T00:12:41.0Z",
                        custom=True,
                        modified="1970-01-01T00:12:42.0Z",
                        id="cat1-deadbeef0",
                        inputs={
                            "create": "cat",
                            "stdin": "",
                        },
                        outputs={
                            "create": "cat",
                            "stderr": "",
                            "stdout": "",
                        },
                        parent=stack_urn
                        + "::pulumi:pulumi:Stack::test-project-test-stack",
                        parent_resource=parent,
                        propertyDependencies={"create": None},
                        provider=provider_urn
                        + "::7160bd4d-b7cb-4fdd-acd5-3a173fd01793",
                        sourcePosition="project:///.../foo.py#3",
                        type="command:local:Command",
                        urn=f"{stack_urn}::command:local:Command::cat1",
                    ),
                    pulumi_state_splitter.model.Resource(
                        created="1970-01-01T00:12:43.0Z",
                        custom=True,
                        dependencies=[
                            true.urn,
                            cat1.urn,
                        ],
                        modified="1970-01-01T00:12:44.0Z",
                        id="cat2-deabdeef2",
                        inputs={
                            "create": "cat",
                            "stdin": "",
                        },
                        outputs={
                            "create": "cat",
                            "stderr": "",
                            "stdout": "",
                        },
                        parent=stack_urn
                        + "::pulumi:pulumi:Stack::test-project-test-stack",
                        parent_resource=parent,
                        propertyDependencies={
                            "create": None,
                            "stdin": [
                                true.urn,
                                cat1.urn,
                            ],
                        },
                        provider=provider_urn
                        + "::7160bd4d-b7cb-4fdd-acd5-3a173fd01793",
                        sourcePosition="project:///.../foo.py#4",
                        type="command:local:Command",
                        urn=f"{stack_urn}::command:local:Command::cat2",
                    ),
                ],
                secrets_providers={
                    "state": {"salt": "v1:foo:v1:bar:baz"},
                    "type": "passphrase",
                },
            ),
            stack="organization/test-project/test-stack",
        ),
        version=3,
    )
