# Neo ERP core service

The system of record for Neo ERP. It starts with one module, **procurement** (suppliers and purchase orders), and a shared **append-only audit log**. This is roadmap step 2, the core skeleton.

Following [docs/architecture.md](../docs/architecture.md), it is one FastAPI service with clear module boundaries, backed by PostgreSQL. Other modules (finance, inventory, ...) will be added as packages next to `procurement`.

## Run it

You need Docker. From the repo root:

```bash
docker compose up --build
docker compose exec core python -m neo_erp.seed   # optional: fictional sample data
```

Then open http://localhost:8000/docs for the interactive API.

Run the tests inside the container:

```bash
docker compose exec core pytest
```

### Without Docker

You need Python 3.12+ and a PostgreSQL 16 server with two databases, `neo_erp` and `neo_erp_test`.

```bash
cd core
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env            # adjust the URLs if needed
alembic upgrade head
python -m neo_erp.seed
uvicorn neo_erp.main:app --reload
pytest
```

## Layout

```
core/
  neo_erp/
    main.py              FastAPI app, error handling, request ids
    config.py            settings from NEO_* environment variables
    api_deps.py          shared dependencies (database session, acting identity)
    audit_api.py         read-only API over the audit log
    seed.py              fictional sample data
    common/
      db.py              engine, sessions, model base
      actor.py           who is acting: human, agent or system
      audit.py           the audit_log table and record() helper
      errors.py          business-rule errors (mapped to HTTP codes)
    procurement/
      models.py          Supplier, PurchaseOrder, PurchaseOrderLine
      schemas.py         request and response shapes
      service.py         business rules: the one way to change procurement data
      api.py             HTTP endpoints (thin, call the service)
  migrations/            Alembic migrations
  tests/                 pytest, against a real PostgreSQL
```

## How it fits together

**Service functions are the API.** Everything that changes data goes through a plain Python function in `neo_erp/procurement/service.py`, for example `create_purchase_order_draft(session, data, actor)`. The HTTP endpoints call these functions, and so will the agent layer's MCP tools and the approval queue. That keeps business rules in one place.

**Every change is audited in the same transaction.** Each service function adds an `audit_log` row next to its change but never commits. The caller commits once, so a change and its audit entry are saved together or not at all.

**Who is acting.** Until authentication arrives in a later lesson, callers declare themselves with headers:

| Header | Example | Meaning |
| --- | --- | --- |
| `X-Actor-Id` | `alice@example.com`, `po-drafting-agent` | Required on every write |
| `X-Actor-Type` | `human` (default), `agent`, `system` | Decides what the actor may do |
| `X-Request-ID` | any string | Optional; generated if missing, stored on audit rows |

## Purchase order life cycle

```mermaid
stateDiagram-v2
    [*] --> draft: created by a person
    [*] --> pending_approval: created by an agent
    draft --> pending_approval: submit
    pending_approval --> approved: approve (person only)
    pending_approval --> rejected: reject with reason (person only)
    draft --> cancelled: cancel with reason
    pending_approval --> cancelled: cancel with reason
    approved --> cancelled: cancel with reason (person only)
```

- Drafts and pending orders can be edited. Sending `lines` replaces all lines and recalculates totals.
- Line totals are `quantity x unit_price`, rounded half up to cents. The order's currency defaults to the supplier's.
- Inactive suppliers cannot receive new orders.

## Guardrails built in

- **Agents propose, people decide.** Agent-created orders go straight to `pending_approval`. Agents cannot approve or reject orders, or cancel approved ones.
- **Master data is for people.** Agents cannot create or change suppliers directly. (A later approval-queue lesson can let agents propose such changes.)
- **The audit log is append-only.** A database trigger rejects `UPDATE`, `DELETE` and `TRUNCATE` on `audit_log`, so even a bug or a direct SQL session cannot rewrite history. A database superuser can still disable triggers; in production you would also run the app as a role without that power.

## Audit log columns

| Column | What it holds |
| --- | --- |
| `occurred_at` | When, set by the database |
| `actor_id`, `actor_type` | Who or what acted |
| `action` | Dotted name, e.g. `purchase_order.approve` |
| `entity_type`, `entity_id` | What was changed |
| `inputs` | What the actor asked for (JSON) |
| `outputs` | What the system did: a snapshot, before and after, or the status change (JSON) |
| `reason` | Free-text reason, required for reject and cancel |
| `request_id` | Links entries to one API call |

Read it with `GET /audit-log` (filters: `entity_type`, `entity_id`, `actor_id`, `actor_type`, `action`). There is no write endpoint.

## Endpoints

| Method | Path | What it does |
| --- | --- | --- |
| GET | `/health` | Service and database check |
| GET, POST | `/procurement/suppliers` | List (search, active only) or create |
| GET, PATCH | `/procurement/suppliers/{id}` | Read or update (set `is_active: false` to deactivate) |
| GET, POST | `/procurement/purchase-orders` | List (by status, supplier) or create |
| GET, PATCH | `/procurement/purchase-orders/{id}` | Read or edit |
| POST | `/procurement/purchase-orders/{id}/submit` | draft to pending_approval |
| POST | `/procurement/purchase-orders/{id}/approve` | pending_approval to approved |
| POST | `/procurement/purchase-orders/{id}/reject` | pending_approval to rejected (`{"reason": ...}`) |
| POST | `/procurement/purchase-orders/{id}/cancel` | to cancelled (`{"reason": ...}`) |
| GET | `/audit-log` | Read audit entries, newest first |

## Not yet

Requisitions and quotes, authentication and roles, multi-currency totals, goods receipt and invoice matching. These come with later lessons.
