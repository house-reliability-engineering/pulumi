"""Manipulation of the Pulumi stack state file."""

import pathlib
import shutil
from typing import ClassVar, Iterable, List, Optional, Self, Sequence

import pulumi_state_splitter.fs
import pulumi_state_splitter.model
import pulumi_state_splitter.stored_state


def sorted_resources(
    resources: Iterable[pulumi_state_splitter.model.Resource],
) -> List[pulumi_state_splitter.model.Resource]:
    """Sorts resources to Pulumi's liking.

    Pulumi expects that resources in the resources list do not refer
    to resources later in the list, otherwise it complains, for example:

      ```
      error: snapshot integrity failure; refusing to use it:
       resource <urn-1> refers to unknown provider <urn-2>`
      ```
    """
    # sort by URN first
    urn2resource = dict(sorted((resource.urn, resource) for resource in resources))

    output = {}

    def dependencies_first(resource: pulumi_state_splitter.model.Resource):
        # https://github.com/pulumi/pulumi/blob/91bcce1/pkg/resource/deploy/snapshot.go#L194
        dependencies = resource.dependencies.copy()
        # https://github.com/pulumi/pulumi/blob/91bcce1/pkg/resource/deploy/snapshot.go#L156
        if resource.provider:
            provider_urn = resource.provider.rsplit("::", 1)[0]
            dependencies.append(provider_urn)
        # https://github.com/pulumi/pulumi/blob/91bcce1/pkg/resource/deploy/snapshot.go#L166
        if resource.parent:
            dependencies.append(resource.parent)
        # https://github.com/pulumi/pulumi/blob/v3.256.0/pkg/resource/deploy/snapshot.go#L764-L767
        dependencies.extend(
            urn
            for urns in (resource.propertyDependencies or {}).values()
            for urn in urns or []
        )
        # https://github.com/pulumi/pulumi/blob/v3.256.0/pkg/resource/deploy/snapshot.go#L780-L783
        if resource.deletedWith:
            dependencies.append(resource.deletedWith)
        # https://github.com/pulumi/pulumi/blob/v3.256.0/pkg/resource/deploy/snapshot.go#L796-L799
        dependencies.extend(resource.replaceWith or [])
        # property dependencies usually repeat the resource dependencies
        for dependency in sorted(set(dependencies)):
            dependencies_first(urn2resource[dependency])
        output.setdefault(resource.urn, resource)

    for resource in urn2resource.values():
        dependencies_first(resource)
    return list(output.values())


class StateFile(pulumi_state_splitter.stored_state.StoredState):
    """Represents a Pulumi stack state file."""

    # including the compressed formats, which we can't load
    _STATE_SUFFIXES: ClassVar[Sequence[str]] = (".json", ".json.gz", ".json.zst")

    _LEFTOVER_STATEFILE_SUFFIXES: ClassVar[Sequence[str]] = (
        ".attrs",
        ".bak",
        ".bak.attrs",
    )

    _LEFTOVER_SUBDIRS: ClassVar[Sequence[str]] = (
        "backups",
        "history",
        f"locks/{pulumi_state_splitter.stored_state.StackName.ORGANIZATION}",
    )

    @property
    def path(self) -> pathlib.Path:
        """Path of the state file."""
        return self.backend_dir / ".pulumi" / "stacks" / f"{self.stack_name}.json"

    @property
    def _leftover_files(self) -> List[pathlib.Path]:
        return [
            path
            for suffix in self._LEFTOVER_STATEFILE_SUFFIXES
            if (
                path := pulumi_state_splitter.fs.path_with_suffix(self.path, suffix)
            ).exists()
        ]

    @property
    def _leftover_dirs(self) -> List[pathlib.Path]:
        return [
            path
            for subdir in self._LEFTOVER_SUBDIRS
            if (
                path := self.backend_dir / ".pulumi" / subdir / str(self.stack_name)
            ).exists()
        ]

    @classmethod
    def find(
        cls,
        backend_dir: pathlib.Path,
        stacks_names: Optional[Sequence[pulumi_state_splitter.stored_state.StackName]],
    ) -> Iterable[Self]:
        """Finds file states in the Pulumi backend directory."""
        if stacks_names is None:
            glob_states = cls._glob_all().path
            stacks_names = [
                pulumi_state_splitter.stored_state.StackName(
                    project=path.parent.name,
                    stack=path.with_suffix("").name,
                )
                for path in backend_dir.glob(str(glob_states))
            ]

        return cls._get_existing(backend_dir, stacks_names)

    @classmethod
    def find_deleted(
        cls,
        backend_dir: pathlib.Path,
        stacks_names: Optional[Sequence[pulumi_state_splitter.stored_state.StackName]],
    ) -> Iterable[Self]:
        """Finds stacks deleted by Pulumi which still have some files left.

        `pulumi stack rm` and `pulumi destroy --remove` by default leave
        the backups behind:
        https://github.com/pulumi/pulumi/blob/v3.280.0/pkg/backend/diy/state.go#L428-L431
        """
        pulumi_dir = backend_dir / ".pulumi"

        def names_by_suffixes(suffixes: Iterable[str]):
            return {
                pulumi_state_splitter.stored_state.StackName(
                    project=path.parent.name,
                    stack=path.name.removesuffix(suffix),
                )
                for suffix in suffixes
                for path in (pulumi_dir / "stacks").glob(f"*/*{suffix}")
            }

        leftovers_names = names_by_suffixes(
            f".json{suffix}" for suffix in cls._LEFTOVER_STATEFILE_SUFFIXES
        ) | {
            pulumi_state_splitter.stored_state.StackName(
                project=path.parent.name,
                stack=path.name,
            )
            for subdir in cls._LEFTOVER_SUBDIRS
            for path in (pulumi_dir / subdir).glob("*/*")
            if path.is_dir()
        }
        existing_names = names_by_suffixes(cls._STATE_SUFFIXES)
        return [
            cls(backend_dir=backend_dir, stack_name=stack_name)
            for stack_name in leftovers_names - existing_names
            if stacks_names is None or stack_name in stacks_names
        ]

    @classmethod
    def remove_deleted(
        cls,
        backend_dir: pathlib.Path,
        stacks_names: Optional[Sequence[pulumi_state_splitter.stored_state.StackName]],
    ):
        """Removes the files left by stacks deleted by Pulumi."""
        for state_file in cls.find_deleted(backend_dir, stacks_names):
            state_file.remove()

    def remove(self):
        self.path.unlink(missing_ok=True)
        for path in self._leftover_files:
            path.unlink()
        for path in self._leftover_dirs:
            shutil.rmtree(path)

    def load(self):
        """Loads the contents of the state file."""
        self.state = pulumi_state_splitter.model.State.model_validate_json(
            self.path.read_text()
        )
        if self.state.checkpoint.latest:
            self.state.checkpoint.latest.resources = (
                pulumi_state_splitter.model.Resource.find_parents(
                    self.state.checkpoint.latest.resources
                )
            )

    def save(self):
        """Writes the contents of the state to a file."""
        state = self.state.model_copy(deep=True)
        if state.checkpoint.latest:
            state.checkpoint.latest.resources = sorted_resources(
                state.checkpoint.latest.resources
            )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("w") as f:
            f.write(
                state.model_dump_json(
                    exclude=pulumi_state_splitter.model.State.file_exclude,
                    indent=4,
                )
            )

    @staticmethod
    def remove_pulumi_dir(pulumi_dir: pathlib.Path):
        """Removes `.pulumi` with its metadata files and empty directories.

        Raises `OSError` if there is anything else left in it, possibly a state
        of another stack.
        """
        for meta_file in (pulumi_dir / "meta.yaml", pulumi_dir / "meta.yaml.attrs"):
            meta_file.unlink(missing_ok=True)
        for directory, _, _ in pulumi_dir.walk(top_down=False):
            directory.rmdir()
