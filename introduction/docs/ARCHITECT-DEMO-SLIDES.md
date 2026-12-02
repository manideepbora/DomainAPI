---
marp: true
theme: default
paginate: true
header: 'Domain Vocabulary & Contract Governance'
footer: 'TradeStation Architecture & Engineering'
style: |
  section {
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
    font-size: 24px;
    padding: 40px;
  }
  h1 {
    color: #0d47a1;
  }
  h2 {
    color: #1565c0;
  }
  .highlight {
    background-color: #e3f2fd;
    padding: 10px;
    border-radius: 6px;
    border-left: 5px solid #1976d2;
  }
  .box {
    border: 1px solid #ccc;
    border-radius: 8px;
    padding: 12px 16px;
    margin-bottom: 12px;
  }
---

# Domain Vocabulary & Contract Governance
## Architect Hands-on Demo & Decision Walkthrough

**Audience:** Architecture, Product, Service & Platform Leads  
**Duration:** 30 minutes  
**Goal:** Agree on ownership handoffs, authority transitions, and versioned contract adoption

---

## 1. Meeting Objective & Ownership Separation

<div class="highlight">

**Core Principle:** Keep business meaning and wire contracts decoupled with clear ownership boundaries.
</div>

* **Product Managers (Business Meaning):**
  * Own definitions, business rules, allowed enum values, and conceptual deprecations.
  * Work in business terms, not wire schemas (Protobuf / OpenAPI / JSON Schema).
* **Service Teams (API / Wire Contracts):**
  * Own endpoints, payloads, field types, compatibility, and implementation choices.
  * Choose **when** to adopt new vocabulary versions by updating a pinned version.
* **Platform / Governance (Authority & Verification):**
  * Target: Git-reviewed merge and immutable, versioned registry releases.
  * Target: automated contract validation gates in CI/CD.

---

## 2. End-to-End Governance Workflow

```
[ Product Manager ]
       │  Proposes business meaning (Catalog UI)
       ▼
[ Review & PR ]
       │  Engineering / Architecture reviews vocabulary diff
       ▼
[ Git Merge & Release ]
      │  Target: approved merge produces an immutable registry artifact
       ▼
[ Service Adoption ]
       │  Service pins registry version in contract repo
       ▼
[ Contract Validation ]
          CI gate verifies OpenAPI / Proto contracts against pinned vocabulary
```

**Key Takeaway:** No direct UI push to production. Governance happens through reviewed pull requests and versioned releases.

---

## 3. What This Demo Proves (and Doesn't)

**What It Proves:**
* **PM Accessibility:** PMs propose & review meaning without touching Protobuf or OpenAPI.
* **No UI Backdoors:** The local form applies to demo YAML only; Git MRs and protected merges are production work.
* **Service Independence:** The service contract pins version label `2026.Q3.1`; the local artifact is mutable demo output, not an approved release. Immutable artifacts and reviewed upgrades are target behavior.
* **Local Contract Checks:** A local simulation of the CI gate rejects undefined enum values and unmapped fields; real CI merge enforcement is not yet proven.
* **Design-Time Discovery:** Domains, owners, vocabulary, and a sample Orders operation lead to a locally verified service-owned contract, not a live endpoint.
* **Domain Authoring:** The local form can propose a subdomain, primitive concept, and updates to a domain's owner, purpose, and boundary; approval is simulated, while API interactions remain service-owned.

**What We Do Not Claim Today:**
* **Not production deployment:** Auth, SSO, webhooks, and Confluence sync are Phase 2 gates.
* **Not an IDL generator:** Service teams write and own their contracts; vocabulary validates references.
* **Not automatic legacy ingestion:** Brownfield service onboarding uses a reviewed baseline step.

---

## 4. Live Demo Run of Show (30 Minutes)

We trace a proposed Brokerage subdomain from the catalog into local Git:

1. **Catalog View (2–6 min):** Inspect Brokerage and its Orders subdomain, owners, vocabulary, and sample operation.
2. **Subdomain Proposal (6–12 min):** Propose Positions with its purpose, owner, and boundary; review and approve in demo.
3. **Local Apply (12–16 min):** Apply the proposal, run `git add -N` on the new profile and concepts file, then inspect them with `git diff`.
4. **Updated Catalog (16–20 min):** Show Positions nested under Brokerage; optionally show concept and owner proposals, then inspect the local catalog preview.
5. **Local Contract Check (20–25 min):** Run `vocab lint` on `brokerage-orders-api` against the prebuilt local artifact for pinned version label `2026.Q3.1`.
6. **Gate Simulation (25–28 min):** Run `demo-ci.sh` with `clean`, then break the Orders contract with `expired` and `new-field` and show the gate fail; close with production handoffs.

---

## 5. Key Decisions Needed Today

Please consider these three specific questions during the walkthrough:

1. **Role Ownership:**
   * Do we agree that PMs own business semantics while service teams own wire schemas and wire compatibility?
2. **Authority Transition:**
    * Do we agree that the intended authoritative handoff is a reviewed Git merge followed by an immutable, versioned registry release (rather than direct UI publication)?
3. **Pilot Next Steps:**
   * Which domain and service will pilot this workflow next?
