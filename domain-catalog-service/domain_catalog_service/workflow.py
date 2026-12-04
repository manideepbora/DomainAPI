"""Local pilot for business-owned concept proposals; not a production approval gate."""

from __future__ import annotations

import hashlib
import io
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from ruamel.yaml import YAML


class WorkflowError(Exception):
    pass


class Conflict(WorkflowError):
    pass


def _hash(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


class Workflow:
    def __init__(self, vocab_root: Path, database: Path, approvers: dict[str, str]):
        self.root = Path(vocab_root)
        self.database = Path(database)
        self.approvers = approvers
        self.yaml = YAML()
        self.yaml.preserve_quotes = True
        self.database.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS proposals (
                id INTEGER PRIMARY KEY, concept_id TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'edit_concept',
                author TEXT NOT NULL,
                base_hash TEXT NOT NULL, content TEXT NOT NULL, content_hash TEXT NOT NULL,
                state TEXT NOT NULL, approver TEXT, approved_at TEXT
            )""")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(proposals)")}
            if "kind" not in columns:
                db.execute("ALTER TABLE proposals ADD COLUMN kind TEXT NOT NULL DEFAULT 'edit_concept'")

    def _db(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.database)
        db.row_factory = sqlite3.Row
        return db

    def _source(self, concept_id: str):
        parts = concept_id.split("/")
        if len(parts) != 3 or parts[1] != "v1" or not all(
            part.replace("_", "").isalnum() for part in parts
        ):
            raise WorkflowError("invalid concept ID")
        domain, _, name = parts
        path = self.root / "domains" / domain / "v1" / "concepts.yaml"
        if not path.is_file():
            raise WorkflowError("unknown domain")
        concepts = self.yaml.load(path.read_text())
        concept = next((item for item in concepts if item["concept"] == name), None)
        if concept is None:
            raise WorkflowError("unknown concept")
        enum_path = self.root / "domains" / concept["enum_ref"].split("#")[0] if concept.get("enum_ref") else None
        enum_key = concept["enum_ref"].split("#")[1] if enum_path else None
        enum_doc = self.yaml.load(enum_path.read_text()) if enum_path else None
        values = enum_doc[enum_key]["values"] if enum_doc else []
        return path, concepts, concept, enum_path, enum_doc, values

    def _domain_profile(self, domain: str):
        if not domain or not domain.replace("_", "").isalnum():
            raise WorkflowError("invalid domain")
        path = self.root / "domains" / domain / "v1" / "domain.yaml"
        if not path.is_file():
            raise WorkflowError("domain profile not found")
        profile = self.yaml.load(path.read_text())
        if not isinstance(profile, dict) or profile.get("domain") != domain:
            raise WorkflowError("invalid domain profile")
        return path, profile

    def current_domain_owner(self, domain: str) -> str:
        _, profile = self._domain_profile(domain)
        return profile.get("business_owner", "")

    def current_domain_profile(self, domain: str) -> dict:
        _, profile = self._domain_profile(domain)
        return {
            "business_owner": profile.get("business_owner", ""),
            "purpose": profile.get("purpose", ""),
            "owns": list(profile.get("owns", [])),
            "does_not_own": list(profile.get("does_not_own", [])),
        }

    def current(self, concept_id: str) -> dict:
        _, _, concept, _, _, values = self._source(concept_id)
        return {
            "concept_id": concept_id,
            "business_owner": concept.get("business_owner", ""),
            "description": concept.get("description", "").strip(),
            "value_descriptions": {v["canonical"]: v.get("description", "") for v in values},
        }

    def _base_hash(self, concept_id: str) -> str:
        _, _, concept, _, _, values = self._source(concept_id)
        return _hash({"concept": dict(concept), "values": [dict(v) for v in values]})

    def propose_new_concept(self, domain: str, name: str, author: str,
                            description: str, tech_owner: str, value_type: str) -> int:
        _, profile = self._domain_profile(domain)
        name = name.strip()
        description = description.strip()
        tech_owner = tech_owner.strip()
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", name):
            raise WorkflowError("concept name must be a lowercase identifier using letters, numbers, and underscores")
        if not description or len(description) > 4000:
            raise WorkflowError("a definition of 1-4000 characters is required")
        if not tech_owner or len(tech_owner) > 254:
            raise WorkflowError("a technical owner of 1-254 characters is required")
        if value_type not in {"string", "integer", "number", "boolean"}:
            raise WorkflowError("choose a supported primitive type")
        concept_id = f"{domain}/v1/{name}"
        from vocab.registry import compile_registry

        if compile_registry(self.root).get(concept_id):
            raise WorkflowError("that concept ID already exists")
        content = {
            "domain": domain,
            "concept": name,
            "tech_owner": tech_owner,
            "business_owner": profile.get("business_owner", ""),
            "description": description,
            "type": value_type,
        }
        return self._insert_proposal("new_concept", concept_id, author, content,
                                     self._base_hash_for("new_concept", concept_id, content))

    def propose_domain_owner(self, domain: str, author: str, business_owner: str) -> int:
        current = self.current_domain_profile(domain)
        return self.propose_domain_profile(
            domain, author, business_owner, current["purpose"], current["owns"],
            current["does_not_own"],
        )

    def propose_domain_profile(self, domain: str, author: str, business_owner: str,
                               purpose: str, owns: list[str],
                               does_not_own: list[str]) -> int:
        _, current = self._domain_profile(domain)
        business_owner = business_owner.strip()
        purpose = purpose.strip()
        owns = [item.strip() for item in owns if item.strip()]
        does_not_own = [item.strip() for item in does_not_own if item.strip()]
        if not business_owner or len(business_owner) > 128:
            raise WorkflowError("a business owner of 1-128 characters is required")
        if not purpose or len(purpose) > 1000:
            raise WorkflowError("a purpose of 1-1000 characters is required")
        if not owns or not does_not_own:
            raise WorkflowError("list at least one owned responsibility and one exclusion")
        if any(len(item) > 250 for item in owns + does_not_own):
            raise WorkflowError("each responsibility must be 250 characters or fewer")
        content = {"business_owner": business_owner, "purpose": purpose,
                   "owns": owns, "does_not_own": does_not_own}
        if content == self.current_domain_profile(domain):
            raise WorkflowError("no domain profile change was made")
        return self._insert_proposal("update_domain_profile", domain, author, content,
                                     self._base_hash_for("update_domain_profile", domain, content))

    def propose_subdomain(self, parent_domain: str, domain: str, name: str,
                          purpose: str, business_owner: str, owns: list[str],
                          does_not_own: list[str], author: str) -> int:
        _, parent_profile = self._domain_profile(parent_domain)
        if parent_profile.get("parent_domain"):
            raise WorkflowError("subdomains can only be added under a top-level domain")
        domain = domain.strip()
        name = name.strip()
        purpose = purpose.strip()
        business_owner = business_owner.strip()
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", domain):
            raise WorkflowError("subdomain ID must be a lowercase identifier using letters, numbers, and underscores")
        if not name or len(name) > 100:
            raise WorkflowError("a display name of 1-100 characters is required")
        if not purpose or len(purpose) > 1000:
            raise WorkflowError("a purpose of 1-1000 characters is required")
        if not business_owner or len(business_owner) > 128:
            raise WorkflowError("a business owner of 1-128 characters is required")
        owns = [item.strip() for item in owns if item.strip()]
        does_not_own = [item.strip() for item in does_not_own if item.strip()]
        if not owns or not does_not_own:
            raise WorkflowError("list at least one owned responsibility and one exclusion")
        if any(len(item) > 250 for item in owns + does_not_own):
            raise WorkflowError("each responsibility must be 250 characters or fewer")
        profile_path = self.root / "domains" / domain / "v1" / "domain.yaml"
        if profile_path.exists() or (self.root / "domains" / domain).exists():
            raise WorkflowError("that domain ID already exists")
        content = {
            "parent_domain": parent_domain,
            "domain": domain,
            "name": name,
            "business_owner": business_owner,
            "purpose": purpose,
            "owns": owns,
            "does_not_own": does_not_own,
        }
        return self._insert_proposal("create_subdomain", parent_domain, author, content,
                                     self._base_hash_for("create_subdomain", parent_domain, content))

    def _insert_proposal(self, kind: str, target: str, author: str,
                         content: dict, base_hash: str) -> int:
        with self._db() as db:
            cursor = db.execute(
                """INSERT INTO proposals
                   (concept_id, kind, author, base_hash, content, content_hash, state)
                   VALUES (?, ?, ?, ?, ?, ?, 'draft')""",
                (target, kind, author, base_hash, json.dumps(content), _hash(content)),
            )
            return cursor.lastrowid

    def propose(self, concept_id: str, author: str, description: str,
                value_descriptions: dict[str, str]) -> int:
        current = self.current(concept_id)
        if not current["business_owner"]:
            raise WorkflowError("this concept has no business owner")
        description = description.strip()
        if not description or len(description) > 4000:
            raise WorkflowError("a definition of 1-4000 characters is required")
        if set(value_descriptions) != set(current["value_descriptions"]):
            raise WorkflowError("enum values cannot be added or removed through this pilot form")
        if any(not value.strip() or len(value) > 1000 for value in value_descriptions.values()):
            raise WorkflowError("each enum value needs a meaning of 1-1000 characters")
        content = {"description": description,
                   "value_descriptions": {key: value.strip() for key, value in value_descriptions.items()}}
        if content == {key: current[key] for key in content}:
            raise WorkflowError("no business meaning changed")
        return self._insert_proposal("edit_concept", concept_id, author, content,
                                     self._base_hash(concept_id))

    def _base_hash_for(self, kind: str, target: str, content: dict) -> str:
        if kind == "edit_concept":
            return self._base_hash(target)
        if kind == "new_concept":
            _, concepts = self._source_for_new_concept(content["domain"])
            _, profile = self._domain_profile(content["domain"])
            return _hash({"profile": dict(profile), "concepts": [dict(item) for item in concepts],
                          "target": target})
        if kind == "create_subdomain":
            _, profile = self._domain_profile(target)
            target_exists = (self.root / "domains" / content["domain"]).exists()
            return _hash({"profile": dict(profile), "subdomains": self._subdomains(target),
                          "target_exists": target_exists})
        _, profile = self._domain_profile(target)
        return _hash(dict(profile))

    def _subdomains(self, parent_domain: str) -> list[str]:
        children = []
        for path in self.root.glob("domains/*/v1/domain.yaml"):
            profile = self.yaml.load(path.read_text()) or {}
            if profile.get("parent_domain") == parent_domain:
                children.append(profile["domain"])
        return sorted(children)

    def _source_for_new_concept(self, domain: str):
        path = self.root / "domains" / domain / "v1" / "concepts.yaml"
        if not path.is_file():
            raise WorkflowError("domain concepts file not found")
        concepts = self.yaml.load(path.read_text()) or []
        if not isinstance(concepts, list):
            raise WorkflowError("domain concepts file must contain a list")
        return path, concepts

    def _approval_owner(self, proposal: dict) -> str:
        if proposal["kind"] == "edit_concept":
            return self.current(proposal["concept_id"])["business_owner"]
        domain = (proposal["content"]["domain"] if proposal["kind"] == "new_concept"
              else proposal["content"]["parent_domain"]
              if proposal["kind"] == "create_subdomain" else proposal["concept_id"])
        _, profile = self._domain_profile(domain)
        return profile.get("business_owner", "")

    def get(self, proposal_id: int) -> dict:
        with self._db() as db:
            row = db.execute("SELECT * FROM proposals WHERE id = ?", (proposal_id,)).fetchone()
        if row is None:
            raise WorkflowError("unknown proposal")
        result = dict(row)
        result["content"] = json.loads(result["content"])
        return result

    def list(self) -> list[dict]:
        with self._db() as db:
            rows = db.execute("SELECT id FROM proposals ORDER BY id DESC").fetchall()
        return [self.get(row["id"]) for row in rows]

    def _check_base(self, proposal: dict) -> None:
        current_hash = self._base_hash_for(
            proposal["kind"], proposal["concept_id"], proposal["content"]
        )
        if proposal["base_hash"] != current_hash:
            raise Conflict("the approved source changed; start a new proposal from the latest definition")

    def approve(self, proposal_id: int, actor: str) -> None:
        proposal = self.get(proposal_id)
        owner = self._approval_owner(proposal)
        if not actor or self.approvers.get(owner) != actor:
            raise WorkflowError("only the configured business approver may approve")
        if proposal["state"] != "draft":
            raise WorkflowError("only a draft can be approved")
        self._check_base(proposal)
        with self._db() as db:
            db.execute(
                """UPDATE proposals SET state = 'approved', approver = ?, approved_at = ?
                   WHERE id = ? AND state = 'draft'""",
                (actor, datetime.now(timezone.utc).isoformat(), proposal_id),
            )

    def apply(self, proposal_id: int) -> None:
        proposal = self.get(proposal_id)
        if proposal["state"] != "approved":
            raise WorkflowError("explicit business approval is required")
        if _hash(proposal["content"]) != proposal["content_hash"]:
            raise WorkflowError("approved content has changed")
        self._check_base(proposal)
        if proposal["kind"] == "edit_concept":
            path, concepts, _, enum_path, enum_doc, values = self._source(proposal["concept_id"])
            for value in values:
                value["description"] = proposal["content"]["value_descriptions"][value["canonical"]]
            name = proposal["concept_id"].split("/")[-1]
            next(item for item in concepts if item["concept"] == name)["description"] = proposal["content"]["description"]
            if enum_path:
                enum_text = io.StringIO()
                self.yaml.dump(enum_doc, enum_text)
                enum_path.write_text(enum_text.getvalue())
        elif proposal["kind"] == "new_concept":
            path, concepts = self._source_for_new_concept(proposal["content"]["domain"])
            concepts.append({
                "concept": proposal["content"]["concept"],
                "domain": proposal["content"]["domain"],
                "tech_owner": proposal["content"]["tech_owner"],
                "business_owner": proposal["content"]["business_owner"],
                "status": "active",
                "since": self.root.joinpath("VERSION").read_text().strip(),
                "description": proposal["content"]["description"],
                "type": proposal["content"]["type"],
            })
        elif proposal["kind"] == "create_subdomain":
            domain = proposal["content"]["domain"]
            path = self.root / "domains" / domain / "v1"
            if path.exists():
                raise Conflict("the proposed subdomain now exists; start a new proposal")
            path.mkdir(parents=True)
            profile = {key: proposal["content"][key] for key in (
                "domain", "name", "parent_domain", "business_owner", "purpose",
                "owns", "does_not_own",
            )}
            profile["interactions"] = []
            with (path / "domain.yaml").open("w") as stream:
                self.yaml.dump(profile, stream)
            (path / "concepts.yaml").write_text("[]\n")
            with self._db() as db:
                db.execute("UPDATE proposals SET state = 'applied' WHERE id = ?", (proposal_id,))
            return
        elif proposal["kind"] in {"update_domain_owner", "update_domain_profile"}:
            path, profile = self._domain_profile(proposal["concept_id"])
            profile.update(proposal["content"])

        concept_text = io.StringIO()
        if proposal["kind"] in {"update_domain_owner", "update_domain_profile"}:
            self.yaml.dump(profile, concept_text)
        else:
            self.yaml.dump(concepts, concept_text)
        path.write_text(concept_text.getvalue())
        with self._db() as db:
            db.execute("UPDATE proposals SET state = 'applied' WHERE id = ?", (proposal_id,))