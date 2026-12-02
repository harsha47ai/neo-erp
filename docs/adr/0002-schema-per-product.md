# 0002: One PostgreSQL database, one schema per product

Status: accepted, 2026-12-02

## Context

Products need their own data, but reports and cross-product workflows (order to cash, procure to pay) need to see data from several products.

## Decision

One database, `neo_erp`. Each product owns one schema: `inventory`, `sales`, `procurement`, `finance`, `crm`, `hr`, `manufacturing`. Shared records live in `platform` (audit log, approval queue, outbox events, document numbering). The list lives in `neo_erp/platform/products.py` (`SCHEMAS`).

Rules:

1. A product writes only to its own schema. It reads another product's data through that product's service functions.
2. Every table is created and changed by an Alembic migration in `migrations/versions/`.
3. Posted records (stock moves, journal entries, the audit log) are never updated or deleted. Mistakes are corrected by a reversing entry, and a database trigger enforces this where it matters.
4. Money is `numeric` with a currency code, never a float.

## Consequences

- Joins for reports stay simple, and there is one database to back up.
- A product can later move to its own database: its tables are already separate.
- The sales and inventory tables of the first order desk still live in `public` and are created on start-up. They move into their schemas, under migrations, when those products are rebuilt.
