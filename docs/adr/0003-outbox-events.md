# 0003: Products talk through an event outbox

Status: accepted, 2026-12-02

## Context

When one product changes something, others often need to react: a confirmed sales order should reserve stock and later create an invoice. Calling the other product directly ties them together and fails when they run in separate containers.

## Decision

A product records an event with `neo_erp.platform.events.emit(session, "sales.order_confirmed", {...})` in the same transaction as the change. Other products register handlers with `@handles("sales.order_confirmed")`. The event worker (`python -m neo_erp.platform.worker`, the `worker` service in Docker Compose) delivers pending events from `platform.outbox_event`.

- An event exists if and only if its change was committed.
- Each handler runs in a savepoint. If it fails, its work is undone, the error is stored on the event, and it is retried up to five times.
- Handlers must be idempotent, because an event can be delivered twice if the worker stops at the wrong moment.
- Event names are `<product>.<what_happened>`, in the past tense.

## Consequences

- Products stay decoupled and work the same in one container or many.
- Reactions are eventually consistent: usually within a second, not inside the original request.
