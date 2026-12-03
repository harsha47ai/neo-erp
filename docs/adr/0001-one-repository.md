# 0001: One repository for every product

Status: accepted, 2026-12-02

## Context

Neo ERP is a set of products: Inventory, Sales, Procurement, Finance and Accounting, CRM, HR and Manufacturing, plus a shared platform and the Command Centre that ties them together. Each product must be able to run in its own container.

The products share most of their data. Confirming a sales order reserves stock, posts revenue to the ledger and updates the customer. A shared core (actors, audit log, approval queue, numbering, events) is used by every product.

## Decision

Keep every product in this one repository, each in its own package `neo_erp/<product>/`, with its own database schema, tests in `tests/<product>/` and its own Docker image.

## Consequences

- A change that crosses products is one pull request with one CI run, not several that must land in order.
- The shared core is imported, not published and versioned, so it cannot drift between products.
- Boundaries are kept by rules, not by repository walls: a product writes only its own schema ([0002](0002-schema-per-product.md)) and reaches other products through their service functions or events ([0003](0003-outbox-events.md)).
- If a product later needs its own release cycle or team, it can move out with its package, schema, migrations and tests.
