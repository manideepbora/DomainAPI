"""Read fields out of API specs, whatever the IDL.

OpenAPI 3.1, AsyncAPI 2.6 and Proto all express the same idea -- a named field
with a type -- in three different shapes. Everything downstream (lint, gap
report, catalog coverage) works on the single `SpecField` record produced here,
so adding a fourth IDL later means adding one reader, not touching the gate.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

CONCEPT_KEY = "x-concept"
PROTO_CONCEPT_RE = re.compile(
    r"\[\s*\(\s*ts\.vocabulary\.concept\s*\)\s*=\s*\"([^\"]+)\"\s*\]"
)
PROTO_FIELD_RE = re.compile(
    r"^\s*(?:repeated\s+|optional\s+)?([A-Za-z0-9_.]+)\s+([a-z_][A-Za-z0-9_]*)\s*=\s*\d+"
)
PROTO_MESSAGE_RE = re.compile(r"^\s*message\s+([A-Za-z0-9_]+)\s*\{")


@dataclass
class SpecField:
    """One field in one spec, normalised across IDLs."""

    spec: Path
    kind: str  # openapi | asyncapi | proto
    schema: str
    name: str
    line: int
    declared_type: str | None = None
    enum_values: list[str] = field(default_factory=list)
    concept_ref: str | None = None

    @property
    def key(self) -> str:
        """Stable identity for baselining. Survives line-number churn."""
        return f"{self.spec.name}::{self.schema}::{self.name}"

    @property
    def provisional(self) -> bool:
        return bool(self.concept_ref) and self.concept_ref.startswith("local/")

    @property
    def location(self) -> str:
        return f"{self.spec}:{self.line}"


@dataclass
class Spec:
    path: Path
    kind: str
    title: str
    version: str
    domain: str | None
    owner: str | None
    fields: list[SpecField] = field(default_factory=list)
    vocabulary_version: str | None = None


def discover(specs_path: Path) -> list[Path]:
    """Find every spec file under a path, in a stable order."""
    specs_path = Path(specs_path)
    if specs_path.is_file():
        return [specs_path]
    out: list[Path] = []
    for pattern in ("*.openapi.yaml", "*.openapi.yml", "*.asyncapi.yaml", "*.asyncapi.yml", "*.proto"):
        out.extend(sorted(specs_path.rglob(pattern)))
    return out


def read(path: Path) -> Spec:
    path = Path(path)
    if path.suffix == ".proto":
        return _read_proto(path)
    return _read_structured(path)


def read_all(specs_path: Path) -> list[Spec]:
    return [read(p) for p in discover(specs_path)]


# --------------------------------------------------------------------------
# OpenAPI / AsyncAPI
# --------------------------------------------------------------------------


def _read_structured(path: Path) -> Spec:
    text = path.read_text()
    data = yaml.safe_load(text) or {}
    kind = "asyncapi" if "asyncapi" in data else "openapi"
    info = data.get("info", {}) or {}

    spec = Spec(
        path=path,
        kind=kind,
        title=info.get("title", path.stem),
        version=str(info.get("version", "0.0.0")),
        domain=info.get("x-domain"),
        owner=info.get("x-owner"),
        vocabulary_version=info.get("x-vocabulary-version"),
    )

    schemas = ((data.get("components") or {}).get("schemas") or {})
    line_index = _build_line_index(text)

    for schema_name, schema in schemas.items():
        props = (schema or {}).get("properties") or {}
        for field_name, field_def in props.items():
            field_def = field_def or {}
            spec.fields.append(
                SpecField(
                    spec=path,
                    kind=kind,
                    schema=schema_name,
                    name=field_name,
                    line=line_index.get(field_name, 0),
                    declared_type=field_def.get("type"),
                    enum_values=[str(v) for v in (field_def.get("enum") or [])],
                    concept_ref=field_def.get(CONCEPT_KEY),
                )
            )
    return spec


def _build_line_index(text: str) -> dict[str, int]:
    """Map a property name to the line it is declared on.

    Approximate by design: we want a clickable location in the gate output,
    not a parser with position tracking. First occurrence wins.
    """
    index: dict[str, int] = {}
    for n, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*:", stripped)
        if m and m.group(1) not in index:
            index[m.group(1)] = n
    return index


# --------------------------------------------------------------------------
# Proto
# --------------------------------------------------------------------------


def _read_proto(path: Path) -> Spec:
    """Extract fields and their vocabulary options from a .proto file.

    A line-based reader rather than a full protobuf parser: the gate only needs
    field name, type and the concept option, and depending on protoc here would
    put a compiler on the critical path of a lint.
    """
    text = path.read_text()
    package = ""
    domain = None
    owner = None
    current_message = ""
    fields: list[SpecField] = []

    for n, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("//")[0] if "//" not in raw or "concept" not in raw else raw
        stripped = raw.strip()

        if stripped.startswith("package "):
            package = stripped[len("package "):].rstrip(";").strip()
        if stripped.startswith("// x-domain:"):
            domain = stripped.split(":", 1)[1].strip()
        if stripped.startswith("// x-owner:"):
            owner = stripped.split(":", 1)[1].strip()

        m_msg = PROTO_MESSAGE_RE.match(raw)
        if m_msg:
            current_message = m_msg.group(1)
            continue
        if stripped.startswith("}"):
            current_message = ""
            continue

        m_field = PROTO_FIELD_RE.match(line)
        if m_field and current_message:
            declared_type, field_name = m_field.group(1), m_field.group(2)
            m_concept = PROTO_CONCEPT_RE.search(raw)
            fields.append(
                SpecField(
                    spec=path,
                    kind="proto",
                    schema=current_message,
                    name=field_name,
                    line=n,
                    declared_type=_proto_type(declared_type),
                    enum_values=[],
                    concept_ref=m_concept.group(1) if m_concept else None,
                )
            )

    return Spec(
        path=path,
        kind="proto",
        title=package or path.stem,
        version="1",
        domain=domain,
        owner=owner,
        fields=fields,
    )


_PROTO_SCALARS = {
    "string": "string",
    "bool": "boolean",
    "double": "number",
    "float": "number",
    "int32": "integer",
    "int64": "integer",
    "uint32": "integer",
    "uint64": "integer",
    "sint32": "integer",
    "sint64": "integer",
}


def _proto_type(proto_type: str) -> str:
    return _PROTO_SCALARS.get(proto_type, proto_type)
