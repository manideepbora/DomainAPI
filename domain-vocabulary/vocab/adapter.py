"""Generate the legacy adapter config from the vocabulary.

This is the piece that makes legacy translation a DERIVED artifact. Today those
mappings live as hand-written translation classes in several services, which is
why they drift apart. Here the mapping is declared once, in
`deprecated_aliases`, and the adapter config regenerates on every change --
so adding a new legacy mapping is a one-line YAML PR, not a code change.

Runtime flow at the order gateway boundary:

    LegacyOMS emits ord_status=0
      -> adapter looks up (LegacyOMS, ord_status, 0)
      -> gateway emits order_status=open
      -> Data Lake, PartnerAPI, CRM and MCP servers all see canonical
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml

from .registry import Registry


def generate(registry: Registry, domain: str | None = None) -> dict:
    mappings = []
    for concept in sorted(registry.concepts.values(), key=lambda c: c.id):
        if domain and concept.domain != domain:
            continue
        for alias in concept.aliases:
            mappings.append(
                {
                    "source_system": alias.source,
                    "source_field": alias.field_name,
                    "source_value": alias.value,
                    "source_type": alias.type,
                    "canonical_field": concept.canonical_name,
                    "canonical_value": alias.canonical or concept.canonical_name,
                    "concept": concept.id,
                    "sunset": alias.sunset,
                    **({"reason": alias.reason} if alias.reason else {}),
                }
            )

    return {
        "version": "1.0",
        "generated_from": f"vocabulary@{registry.version}",
        "generated_on": date.today().isoformat(),
        "domain": domain or "all",
        "note": (
            "GENERATED FILE -- do not edit. Source of truth is the vocabulary "
            "registry's deprecated_aliases table. To add a mapping, open a PR there."
        ),
        "mapping_count": len(mappings),
        "mappings": mappings,
    }


def write(config: dict, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(config, sort_keys=False, width=110))
    return path


def summarise(config: dict, limit: int = 6) -> list[str]:
    """Human-readable mapping lines for the demo and the gate log."""
    lines = []
    for m in config["mappings"][:limit]:
        src = f"({m['source_system']}, {m['source_field']}, {m['source_value']})"
        lines.append(f"{src:<46} -> {m['canonical_field']}={m['canonical_value']}")
    remaining = len(config["mappings"]) - limit
    if remaining > 0:
        lines.append(f"... and {remaining} more")
    return lines
