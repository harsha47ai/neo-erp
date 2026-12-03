# Architecture decisions

One short page per decision: the context, what was decided, and what follows from it. A decision is changed by adding a new page that supersedes the old one, never by editing history.

| # | Decision | Status |
| --- | --- | --- |
| [0001](0001-one-repository.md) | One repository for every product | Accepted |
| [0002](0002-schema-per-product.md) | One PostgreSQL database, one schema per product | Accepted |
| [0003](0003-outbox-events.md) | Products talk through an event outbox | Accepted |
| [0004](0004-one-image-per-product.md) | One Docker image per product, built from one Dockerfile | Accepted |
