# 0004: One Docker image per product, built from one Dockerfile

Status: accepted, 2026-12-02

## Decision

`docker/Dockerfile` has a shared `base` stage and one target per image:

| Target | Image | Serves |
| --- | --- | --- |
| `command` | `neo-erp-command` | The Command Centre: every product (`NEO_ERP_PRODUCTS=all`) |
| `sales` | `neo-erp-sales` | Sales only |
| `procurement` | `neo-erp-procurement` | Procurement only |
| `worker` | `neo-erp-worker` | The event worker |
| `migrate` | `neo-erp-migrate` | Runs migrations and sample data, then exits |

A new product adds a three-line target (`FROM server AS <product>` and its `NEO_ERP_PRODUCTS`) and a service in `docker-compose.yml` under the `products` profile.

Every image also serves the platform routes: `/health`, `/audit-log`, `/approval-queue`, `/agent/...` and `/platform/products`.

## Consequences

- Each product can be built, started and scaled on its own, while the code stays in one place.
- Migrations run once, in the `migrate` service, before any server starts, so containers never race to migrate.
