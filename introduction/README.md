# Domain API workspace introduction

This folder is the shared entry point for the domain API pattern. The sibling folders below are kept in one repository for easy reading, but each models a separate repository with its own owner, branches, CI, and release lifecycle. This folder contains common design and rollout guidance, not canonical vocabulary or application code.

## Components

| Folder | Purpose | Start here |
|---|---|---|
| [domain-vocabulary](../domain-vocabulary/README.md) | Approved domain profiles and business concepts, plus compiler and validation tooling | [Orders domain profile](../domain-vocabulary/vocabulary/domains/orders/v1/domain.yaml) |
| [domain-catalog-service](../domain-catalog-service/README.md) | Catalog and proposal-service pilot; future authenticated authoring and publishing app | [Local pilot SOP](../domain-catalog-service/docs/BUSINESS-OWNED-SOP.md) |
| [brokerage-orders-api](../brokerage-orders-api/README.md) | Orders service-owned contract sample | [OpenAPI](../brokerage-orders-api/specs/orders.openapi.yaml) · [Proto](../brokerage-orders-api/specs/orders.proto) |
| [other-service-examples](../other-service-examples/README.md) | CRM and datalake contract fixtures from the POC, not production services | [CRM AsyncAPI](../other-service-examples/crm-customer-sync/specs/customer.asyncapi.yaml) · [PnL OpenAPI](../other-service-examples/datalake-consumer/specs/pnl.openapi.yaml) |

For production adoption, real services should each have their own repository. `other-service-examples` is only a temporary fixture grouping; move CRM and datalake contracts into their owning service repositories when those teams adopt the approach.

## Shared guidance

- [Architect hands-on demo](docs/ARCHITECT-DEMO.md)
- [Architecture and ownership model](docs/business-owned-workflow.md)
- [Production rollout checklist and exit gates](docs/PRODUCTION-ROLLOUT.md)

The intended flow is: product owners approve business meaning in `domain-vocabulary`; a released, immutable registry artifact is consumed by the catalog and pinned by each service; teams update their API contracts in their own repositories and upgrade the vocabulary version through reviewed changes. The catalog must not become a second source of truth.

## Navigation note

Links between folders are relative. In a real rollout each folder would be its own repository, and these would become absolute links to each repository's default branch.

To run the local pilot, run commands from the repository root (`domain-api/`), as described in the [local pilot SOP](../domain-catalog-service/docs/BUSINESS-OWNED-SOP.md).

This folder is an orientation/documentation entry point. Keeping the components in one repository is a convenience for readers, not a recommendation to build a monorepo, nor does it make the current catalog pilot production-ready. See the rollout guide for the required identity, approval, CI enforcement, artifact publishing, and operational gates.
