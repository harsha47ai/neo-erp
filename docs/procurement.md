# Procurement

Suppliers and purchase orders, plus the shared **append-only audit log**. The code lives in [`neo_erp/procurement/`](../neo_erp/procurement/) and [`neo_erp/common/`](../neo_erp/common/), inside the same FastAPI app as sales and inventory.

Procurement needs PostgreSQL: its tables, a sequence for PO numbers and the audit log trigger are created by the Alembic migrations in [`migrations/`](../migrations/). `docker compose up --build` runs Postgres and applies the migrations for you.

## Run it without Docker

You need a PostgreSQL 16 server with two databases, `neo_erp` and `neo_erp_test` (or start just the database with `docker compose up -d db`).

```bash
export NEO_ERP_DATABASE_URL=postgresql+psycopg://neo:neo@localhost:5432/neo_erp
alembic upgrade head
python -m neo_erp.seed                 # sales and inventory sample data
python -m neo_erp.procurement.seed     # suppliers and purchase orders
uvicorn neo_erp.main:app --reload
```

Procurement tests use `NEO_TEST_DATABASE_URL` (default `postgresql+psycopg://neo:neo@localhost:5432/neo_erp_test`):

```bash
python -m pytest tests/procurement
```

## Layout

```
neo_erp/
  api/deps.py            shared dependencies (database session, acting identity)
  api/audit.py           read-only API over the audit log
  common/
    db.py                sessions and the model base for migrated tables
    actor.py             who is acting: human, agent or system
    audit.py             the audit_log table and record() helper
    errors.py            business-rule errors (mapped to HTTP codes)
    request_context.py   the request id stored on audit rows
  approvals/
    models.py            ApprovalRequest: one row per item waiting for a person
    queue.py             open and close requests (called by module services)
    service.py           list the queue, record a decision
    api.py               HTTP endpoints for the queue (/approval-queue)
  procurement/
    models.py            Supplier, PurchaseOrder, PurchaseOrderLine
    schemas.py           request and response shapes
    service.py           business rules: the one way to change procurement data
    api.py               HTTP endpoints (thin, call the service)
    seed.py              fictional sample data
migrations/              Alembic migrations
tests/procurement/       pytest, against a real PostgreSQL
```

## How it fits together

**Service functions are the API.** Everything that changes data goes through a plain Python function in [`neo_erp/procurement/service.py`](../neo_erp/procurement/service.py), for example `create_purchase_order_draft(session, data, actor)`. The HTTP endpoints call these functions, and so will the agent layer's MCP tools and the approval queue. That keeps business rules in one place.

**Every change is audited in the same transaction.** Each service function adds an `audit_log` row next to its change but never commits. The caller commits once, so a change and its audit entry are saved together or not at all.

**Who is acting.** Until there is authentication, callers declare themselves with headers:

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
- **Master data is for people.** Agents cannot create or change suppliers directly. (The approval queue could later let agents propose such changes.)
- **The audit log is append-only.** A database trigger rejects `UPDATE`, `DELETE` and `TRUNCATE` on `audit_log`, so even a bug or a direct SQL session cannot rewrite history. A database superuser can still disable triggers; in production you would also run the app as a role without that power.

## Approval queue

Agents propose; people decide. Every purchase order waiting for approval has one **approval request** in the queue, which a person works through:

1. `GET /approval-queue` lists pending requests, oldest first, each with a one-line summary (for example `PO-000007 to Acme Office Supplies (ACME): 2 lines, USD 57.40`).
2. `GET /approval-queue/{id}` shows the request with the current order.
3. `POST /approval-queue/{id}/decision` records the decision:

```json
{"decision": "approve", "reason": "Within budget"}
{"decision": "approve", "edits": {"lines": [{"description": "A4 paper", "quantity": "5", "unit_price": "4.99"}]}}
{"decision": "reject", "reason": "Wrong supplier"}
```

`edits` takes the same fields as editing an order and is applied before approving, in the same transaction, so an edit never lands without its approval. Rejecting needs a reason and cannot carry edits.

How it stays consistent:

- **The order is the source of truth.** The procurement service opens a request whenever an order enters `pending_approval` (an agent creates it, or a person submits it) and closes it whenever the order leaves: approved, rejected, or `withdrawn` if the order is cancelled first. So the queue and the order's own `/approve` and `/reject` endpoints can never disagree.
- **Only people decide.** Agents get `403`.
- **One decision per request.** The request row is locked while deciding, and a request that is no longer pending returns `409`.
- **Everything is audited.** The queue writes `approval_request.open` and `approval_request.approve` / `.reject` / `.withdraw` entries. The order gets its own `purchase_order.update` (with before and after, under the approver's name) and `purchase_order.approve` or `.reject`.

**How an agent learns the outcome.** For now it asks: `GET /approval-queue?requested_by_id=po-drafting-agent&any=true` returns its requests with `status`, `decision_reason`, `edits` (what the person changed) and who decided.

The sales order desk has its own, older approvals at `/approvals`. Merging the two is an open question in [architecture.md](architecture.md).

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
| GET, POST | `/procurement/suppliers` | List (search, active only) or create |
| GET, PATCH | `/procurement/suppliers/{id}` | Read or update (set `is_active: false` to deactivate) |
| GET, POST | `/procurement/purchase-orders` | List (by status, supplier) or create |
| GET, PATCH | `/procurement/purchase-orders/{id}` | Read or edit |
| POST | `/procurement/purchase-orders/{id}/submit` | draft to pending_approval |
| POST | `/procurement/purchase-orders/{id}/approve` | pending_approval to approved |
| POST | `/procurement/purchase-orders/{id}/reject` | pending_approval to rejected (`{"reason": ...}`) |
| POST | `/procurement/purchase-orders/{id}/cancel` | to cancelled (`{"reason": ...}`) |
| GET | `/approval-queue` | Approval queue (pending by default; filter by `status`, `entity_type`, `entity_id`, `requested_by_id`, or `any=true`) |
| GET | `/approval-queue/{id}` | One request, with the item it is about |
| POST | `/approval-queue/{id}/decision` | Approve (optionally with `edits`) or reject with a reason |
| GET | `/audit-log` | Read audit entries, newest first |

## Not yet

Requisitions and quotes, authentication and roles, multi-currency totals, goods receipt and invoice matching. These are planned.
