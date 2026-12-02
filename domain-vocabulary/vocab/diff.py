"""Breaking-change detection.

Blocks a merge when a spec change would break an existing consumer. To proceed
the PR must do all three things the playbook requires: bump the API major
version, add a deprecation entry to the registry, and set a sunset at least six
months out.

Comparison is against a git ref, so this works the same locally and in CI.
"""

from __future__ import annotations

import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .specs import Spec, read


@dataclass
class Change:
    kind: str
    schema: str
    field: str
    detail: str
    breaking: bool


BREAKING_KINDS = {
    "field-removed",
    "type-changed",
    "enum-value-removed",
    "required-added",
    "concept-changed",
}


def git_show(ref: str, path: Path, repo_root: Path) -> str | None:
    """Fetch a file's contents at a git ref, or None if it did not exist."""
    try:
        rel = Path(path).resolve().relative_to(Path(repo_root).resolve())
    except ValueError:
        rel = Path(path)
    proc = subprocess.run(
        ["git", "show", f"{ref}:{rel.as_posix()}"],
        cwd=repo_root,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return None
    return proc.stdout


def compare(old: Spec, new: Spec) -> list[Change]:
    changes: list[Change] = []
    old_fields = {(f.schema, f.name): f for f in old.fields}
    new_fields = {(f.schema, f.name): f for f in new.fields}

    for key, old_field in old_fields.items():
        schema, name = key
        new_field = new_fields.get(key)

        if new_field is None:
            changes.append(
                Change("field-removed", schema, name, "field no longer present", True)
            )
            continue

        if old_field.declared_type and new_field.declared_type:
            if old_field.declared_type != new_field.declared_type:
                changes.append(
                    Change(
                        "type-changed",
                        schema,
                        name,
                        f"{old_field.declared_type} → {new_field.declared_type}",
                        True,
                    )
                )

        removed_values = [v for v in old_field.enum_values if v not in new_field.enum_values]
        for value in removed_values:
            changes.append(
                Change("enum-value-removed", schema, name, f'value "{value}" removed', True)
            )

        if old_field.concept_ref != new_field.concept_ref:
            changes.append(
                Change(
                    "concept-changed",
                    schema,
                    name,
                    f"{old_field.concept_ref or 'none'} → {new_field.concept_ref or 'none'}",
                    True,
                )
            )

    for key, new_field in new_fields.items():
        if key not in old_fields:
            changes.append(
                Change("field-added", key[0], key[1], "new field", False)
            )

    return changes


def compare_versions(old: Spec, new: Spec) -> tuple[bool, str]:
    """Whether the API major version was bumped between two specs."""
    def major(v: str) -> str:
        return str(v).split(".")[0]

    bumped = major(old.version) != major(new.version)
    return bumped, f"{old.version} → {new.version}"


def diff_spec(path: Path, base_ref: str, repo_root: Path) -> tuple[list[Change], str | None, Spec | None]:
    """Compare one spec against its state at base_ref.

    Returns (changes, skip_reason, old_spec).
    """
    old_text = git_show(base_ref, path, repo_root)
    if old_text is None:
        return [], f"not present at {base_ref} (new file)", None

    suffix = Path(path).name
    with tempfile.TemporaryDirectory() as tmp:
        old_path = Path(tmp) / suffix
        old_path.write_text(old_text)
        old_spec = read(old_path)
    new_spec = read(path)
    return compare(old_spec, new_spec), None, old_spec
