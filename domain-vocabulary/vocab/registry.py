"""Compile the vocabulary YAML source into a local, versioned registry.

This is subsystem S2. It exists because the alternative -- every service
pipeline doing `git clone` of the vocabulary repo -- does not survive scale:
a bad merge breaks every unrelated team at once, builds are not reproducible,
and nobody can upgrade on their own schedule.

This demo writes a version-labelled JSON file. Production distribution must
reject overwrites of an existing version and verify the content digest.
"""

from __future__ import annotations

import hashlib
import math
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml


@dataclass
class Alias:
    """A legacy name/value for a canonical concept, with its sunset date."""

    source: str
    field_name: str
    value: Any
    type: str
    sunset: str
    canonical: str = ""
    reason: str | None = None

    @property
    def protected(self) -> bool:
        """Aliases marked `sunset: never` are permanent third-party contracts."""
        return self.sunset == "never"

    def to_dict(self) -> dict:
        d = {
            "source": self.source,
            "field": self.field_name,
            "value": self.value,
            "type": self.type,
            "sunset": self.sunset,
            "canonical": self.canonical,
        }
        if self.reason:
            d["reason"] = self.reason
        return d


@dataclass
class Concept:
    """One canonical business concept. The unit the whole system turns on."""

    id: str
    canonical_name: str
    domain: str
    tech_owner: str
    status: str
    description: str
    type: str
    business_owner: str | None = None
    format: str | None = None
    since: str | None = None
    examples: list = field(default_factory=list)
    enum_values: list[str] = field(default_factory=list)
    aliases: list[Alias] = field(default_factory=list)
    # deprecation
    deprecated_since: str | None = None
    sunset: str | None = None
    replacement: str | None = None
    reason: str | None = None

    @property
    def is_enum(self) -> bool:
        return bool(self.enum_values)

    @property
    def deprecated(self) -> bool:
        return self.status == "deprecated"

    def to_dict(self) -> dict:
        d = {
            "id": self.id,
            "canonical_name": self.canonical_name,
            "domain": self.domain,
            "tech_owner": self.tech_owner,
            "status": self.status,
            "description": self.description.strip(),
            "type": self.type,
        }
        if self.business_owner:
            d["business_owner"] = self.business_owner
        for key in ("format", "since", "deprecated_since", "sunset", "replacement", "reason"):
            val = getattr(self, key)
            if val:
                d[key] = val
        if self.examples:
            d["examples"] = self.examples
        if self.enum_values:
            d["enum_values"] = self.enum_values
        if self.aliases:
            d["aliases"] = [a.to_dict() for a in self.aliases]
        return d


class Registry:
    """The compiled vocabulary. Read-only at every point of use."""

    def __init__(self, version: str, concepts: dict[str, Concept], digest: str = "",
                 domain_profiles: dict[str, dict] | None = None):
        self.version = version
        self.concepts = concepts
        self.digest = digest
        self.domain_profiles = domain_profiles or {}
        self._tok_cache = None

    # ---------- lookup ----------

    def get(self, concept_id: str) -> Concept | None:
        return self.concepts.get(concept_id)

    def by_canonical_name(self, name: str) -> list[Concept]:
        return [c for c in self.concepts.values() if c.canonical_name == name]

    def domains(self) -> list[str]:
        return sorted({c.domain for c in self.concepts.values()} | self.domain_profiles.keys())

    def in_domain(self, domain: str) -> list[Concept]:
        return sorted(
            (c for c in self.concepts.values() if c.domain == domain),
            key=lambda c: c.canonical_name,
        )

    def search(self, phrase: str) -> list[tuple[int, Concept]]:
        """Rank concepts by relevance to a phrase.

        Deliberately simple -- token overlap over name, description and aliases.
        The job is to stop an engineer inventing `ordQty` when `trade_quantity`
        already exists, and that does not need embeddings.
        """
        terms = [t for t in _tokenize(phrase) if t]
        if not terms:
            return []

        index = self._token_index()
        total = max(len(self.concepts), 1)

        scored = []
        for c in self.concepts.values():
            name_tokens, alias_tokens, desc_tokens = index[c.id]
            score = 0.0
            for t in terms:
                # Weight a term by how rare it is. Without this, "order" -- which
                # appears in most Orders concepts -- drowns out "quantity", and
                # searching "order quantity" returns order_id.
                seen_in = sum(
                    1 for tri in index.values() if t in tri[0] or t in tri[1] or t in tri[2]
                )
                rarity = math.log((total + 1) / (seen_in + 1)) + 1.0
                if t in name_tokens:
                    score += 10 * rarity
                if t in alias_tokens:
                    score += 6 * rarity
                if t in desc_tokens:
                    score += 2 * rarity
            if score:
                # Prefer concepts that match more of the query.
                matched = sum(
                    1 for t in terms
                    if t in name_tokens or t in alias_tokens or t in desc_tokens
                )
                score *= 1 + 0.5 * (matched - 1)
                scored.append((round(score), c))
        return sorted(scored, key=lambda p: (-p[0], p[1].id))

    def _token_index(self) -> dict[str, tuple[set, set, set]]:
        if getattr(self, "_tok_cache", None) is None:
            cache = {}
            for c in self.concepts.values():
                alias_tokens: set[str] = set()
                for a in c.aliases:
                    alias_tokens |= set(_tokenize(str(a.field_name)))
                cache[c.id] = (
                    set(_tokenize(c.canonical_name)),
                    alias_tokens,
                    set(_tokenize(c.description)),
                )
            self._tok_cache = cache
        return self._tok_cache

    def suggest(self, field_name: str) -> Concept | None:
        """Best guess at which concept an unmapped field means."""
        lowered = field_name.lower()
        # exact canonical hit
        for c in self.concepts.values():
            if c.canonical_name.lower() == lowered:
                return c
        # registered alias hit -- this is how we catch ord_status -> order_status
        for c in self.concepts.values():
            for a in c.aliases:
                if str(a.field_name).lower() == lowered:
                    return c
        # token overlap fallback
        ranked = self.search(field_name.replace("_", " "))
        return ranked[0][1] if ranked else None

    # ---------- serialization ----------

    def to_dict(self) -> dict:
        return {
            "vocabulary_version": self.version,
            "digest": self.digest,
            "concept_count": len(self.concepts),
            "domains": self.domains(),
            "domain_profiles": self.domain_profiles,
            "concepts": {cid: c.to_dict() for cid, c in sorted(self.concepts.items())},
        }

    def write(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2) + "\n")
        return path

    @classmethod
    def load(cls, path: Path) -> "Registry":
        data = json.loads(Path(path).read_text())
        concepts = {}
        for cid, c in data["concepts"].items():
            aliases = [
                Alias(
                    source=a["source"],
                    field_name=a["field"],
                    value=a["value"],
                    type=a["type"],
                    sunset=a["sunset"],
                    canonical=a.get("canonical", ""),
                    reason=a.get("reason"),
                )
                for a in c.get("aliases", [])
            ]
            concepts[cid] = Concept(
                id=c["id"],
                canonical_name=c["canonical_name"],
                domain=c["domain"],
                tech_owner=c.get("tech_owner", c.get("owner", "unassigned@tradestation.com")),
                status=c["status"],
                description=c["description"],
                type=c["type"],
                business_owner=c.get("business_owner"),
                format=c.get("format"),
                since=c.get("since"),
                examples=c.get("examples", []),
                enum_values=c.get("enum_values", []),
                aliases=aliases,
                deprecated_since=c.get("deprecated_since"),
                sunset=c.get("sunset"),
                replacement=c.get("replacement"),
                reason=c.get("reason"),
            )
        return cls(data["vocabulary_version"], concepts, data.get("digest", ""),
               data.get("domain_profiles", {}))


def _tokenize(text: str) -> list[str]:
    out, cur = [], []
    for ch in str(text):
        if ch.isalnum():
            cur.append(ch.lower())
        else:
            if cur:
                out.append("".join(cur))
            cur = []
    if cur:
        out.append("".join(cur))
    return out


class CompileError(Exception):
    pass


def compile_registry(vocab_root: Path) -> Registry:
    """Read the YAML source tree and produce a Registry.

    Fails loudly on a malformed registry: a silently half-compiled vocabulary
    would let drift through the gate, which defeats the entire exercise.
    """
    vocab_root = Path(vocab_root)
    version_file = vocab_root / "VERSION"
    if not version_file.exists():
        raise CompileError(f"no VERSION file at {version_file}")
    version = version_file.read_text().strip()

    concepts: dict[str, Concept] = {}
    enum_tables: dict[str, dict] = {}
    domain_profiles: dict[str, dict] = {}

    for profile_path in sorted(vocab_root.glob("domains/*/v1/domain.yaml")):
        profile = yaml.safe_load(profile_path.read_text())
        domain = profile_path.parts[-3]
        if not isinstance(profile, dict) or profile.get("domain") != domain:
            raise CompileError(f"{profile_path}: domain profile must identify {domain}")
        if any(not isinstance(profile.get(key), str) or not profile[key].strip()
               for key in ("name", "purpose", "business_owner")):
            raise CompileError(f"{profile_path}: name, purpose and business_owner are required")
        if any(not isinstance(profile.get(key), list) or
               any(not isinstance(item, str) or not item.strip() for item in profile[key])
               for key in ("owns", "does_not_own")):
            raise CompileError(f"{profile_path}: owns and does_not_own must be lists of text")
        interactions = profile.get("interactions")
        if not isinstance(interactions, list) or any(
            not isinstance(item, dict) or any(
                not isinstance(item.get(key), str) or not item[key].strip()
                for key in ("name", "intent", "protocol", "operation", "contract", "status")
            ) for item in interactions
        ):
            raise CompileError(f"{profile_path}: interactions must have complete entries")
        domain_profiles[domain] = profile

    for domain, profile in domain_profiles.items():
        parent = profile.get("parent_domain")
        if parent is None:
            continue
        if (not isinstance(parent, str) or not parent.replace("_", "").isalnum()
                or parent == domain or parent not in domain_profiles):
            raise CompileError(f"{domain}: parent_domain must reference a different documented domain")
        if domain_profiles[parent].get("parent_domain"):
            raise CompileError(f"{domain}: nested subdomains beyond one level are not supported")

    # --- pass 1: enum tables (concepts reference these) ---
    for enums_path in sorted(vocab_root.glob("domains/*/v1/enums.yaml")):
        domain = enums_path.parts[-3]
        data = yaml.safe_load(enums_path.read_text()) or {}
        for table_name, table in data.items():
            enum_tables[f"{domain}/v1/enums.yaml#{table_name}"] = table

    # --- pass 2: concepts ---
    sources = sorted(vocab_root.glob("domains/*/v1/concepts.yaml"))
    sources += sorted(vocab_root.glob("shared/v1/*.yaml"))
    for concepts_path in sources:
        entries = yaml.safe_load(concepts_path.read_text()) or []
        for entry in entries:
            concept = _build_concept(entry, enum_tables, concepts_path)
            if concept.id in concepts:
                raise CompileError(f"duplicate concept id {concept.id}")
            concepts[concept.id] = concept

    # --- pass 3: deprecations layer over the top ---
    for dep_path in sorted(vocab_root.glob("domains/*/v1/deprecations.yaml")):
        domain = dep_path.parts[-3]
        entries = yaml.safe_load(dep_path.read_text()) or []
        for entry in entries:
            cid = f"{domain}/v1/{entry['concept']}"
            existing = concepts.get(cid)
            if existing:
                existing.status = "deprecated"
                existing.deprecated_since = entry.get("deprecated_since")
                existing.sunset = entry.get("sunset")
                existing.replacement = entry.get("replacement")
                existing.reason = entry.get("reason")
            else:
                concepts[cid] = Concept(
                    id=cid,
                    canonical_name=entry["concept"],
                    domain=domain,
                    tech_owner=entry.get("tech_owner", entry.get("owner", "architecture@tradestation.com")),
                    status="deprecated",
                    description=entry.get("reason", "Deprecated concept."),
                    type=entry.get("type", "string"),
                    deprecated_since=entry.get("deprecated_since"),
                    sunset=entry.get("sunset"),
                    replacement=entry.get("replacement"),
                    reason=entry.get("reason"),
                )

    # --- pass 4: scalar alias tables (P&L style, no enum values) ---
    for table_key, table in enum_tables.items():
        if not table.get("scalar"):
            continue
        domain = table_key.split("/")[0]
        for value_def in table.get("values", []):
            cid = f"{domain}/v1/{value_def['canonical']}"
            concept = concepts.get(cid)
            if concept:
                concept.aliases.extend(_build_aliases(value_def, default_field=concept.canonical_name))

    digest = hashlib.sha256(json.dumps({
        "concepts": {cid: c.to_dict() for cid, c in sorted(concepts.items())},
        "domain_profiles": domain_profiles,
    }, sort_keys=True).encode()).hexdigest()[:16]

    return Registry(version, concepts, digest, domain_profiles)


def _build_concept(entry: dict, enum_tables: dict, path: Path) -> Concept:
    domain = entry["domain"]
    name = entry["concept"]
    cid = f"{domain}/v1/{name}"

    enum_values: list[str] = []
    aliases: list[Alias] = []

    enum_ref = entry.get("enum_ref")
    if enum_ref:
        table = enum_tables.get(enum_ref)
        if table is None:
            raise CompileError(f"{path}: concept {cid} references unknown enum table {enum_ref}")
        for value_def in table.get("values", []):
            enum_values.append(value_def["canonical"])
            aliases.extend(_build_aliases(value_def, default_field=table.get("field", name)))

    return Concept(
        id=cid,
        canonical_name=name,
        domain=domain,
        tech_owner=entry.get("tech_owner", entry.get("owner", "unassigned@tradestation.com")),
        status=entry.get("status", "active"),
        description=entry.get("description", ""),
        type=entry.get("type", "string"),
        business_owner=entry.get("business_owner"),
        format=entry.get("format"),
        since=entry.get("since"),
        examples=[str(e) for e in entry.get("examples", [])],
        enum_values=enum_values,
        aliases=aliases,
    )


def _build_aliases(value_def: dict, default_field: str) -> list[Alias]:
    """Flatten one canonical value's aliases, keeping the link back to it.

    That link is what lets the adapter generator emit
    (OXC, ord_status, 0) -> order_status=open without a second lookup.
    """
    out = []
    for a in value_def.get("deprecated_aliases", []):
        out.append(
            Alias(
                source=a["source"],
                field_name=a.get("field", default_field),
                value=a["value"],
                type=a.get("type", "string"),
                sunset=str(a.get("sunset", "unset")),
                canonical=value_def["canonical"],
                reason=a.get("reason"),
            )
        )
    return out
