"""The ratchet's memory.

`.vocab-baseline.yaml` records the fields that were already non-compliant when
a team onboarded. Those are grandfathered; anything new is not. The file lives
in the service repo, is reviewed like code, and shrinks in PRs -- which makes
it a progress report nobody has to write.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

BASELINE_FILENAME = ".vocab-baseline.yaml"


@dataclass
class Baseline:
    created: str = ""
    vocabulary_version: str = ""
    note: str = ""
    entries: dict[str, str] = field(default_factory=dict)  # field key -> reason

    # ---------- construction ----------

    @classmethod
    def empty(cls) -> "Baseline":
        return cls()

    @classmethod
    def load(cls, path: Path) -> "Baseline":
        path = Path(path)
        if not path.exists():
            return cls.empty()
        data = yaml.safe_load(path.read_text()) or {}
        return cls(
            created=data.get("created", ""),
            vocabulary_version=data.get("vocabulary_version", ""),
            note=data.get("note", ""),
            entries=dict(data.get("grandfathered", {}) or {}),
        )

    @classmethod
    def from_findings(cls, findings, vocabulary_version: str) -> "Baseline":
        entries = {}
        for f in findings:
            entries.setdefault(f.field.key, f.message)
        return cls(
            created=date.today().isoformat(),
            vocabulary_version=vocabulary_version,
            note=(
                "Fields that were already non-canonical at onboarding. These are "
                "grandfathered in `ratchet` mode so existing debt cannot fail a build. "
                "Delete a line once the field is migrated -- the ratchet tightens by one "
                "notch, permanently. When this file is empty, switch to mode: strict."
            ),
            entries=entries,
        )

    # ---------- use ----------

    def covers(self, spec_field) -> bool:
        return spec_field.key in self.entries

    def __len__(self) -> int:
        return len(self.entries)

    def prune(self, still_failing: set[str]) -> list[str]:
        """Drop entries that now pass. Returns what was removed."""
        removed = [k for k in self.entries if k not in still_failing]
        for k in removed:
            del self.entries[k]
        return sorted(removed)

    def write(self, path: Path) -> Path:
        path = Path(path)
        payload = {
            "created": self.created or date.today().isoformat(),
            "vocabulary_version": self.vocabulary_version,
            "note": self.note,
            "grandfathered": dict(sorted(self.entries.items())),
        }
        path.write_text(yaml.safe_dump(payload, sort_keys=False, width=100))
        return path
