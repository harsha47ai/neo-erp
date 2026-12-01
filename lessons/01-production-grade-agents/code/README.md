# Code: production-grade agents

A small sales and inventory app (FastAPI, SQLModel, SQLite) with an order desk agent on top. See the [lesson guide](../README.md) for the concepts and the [exercise](../exercise.md) to try next.

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # leave ANTHROPIC_API_KEY empty for mock mode
python -m neo_erp.seed
python -m pytest
uvicorn neo_erp.main:app --reload # http://localhost:8000 (the order desk page) and /docs (the API)
```

Or with `make`: `make install`, `make test`, `make run-mock`, `make run`, `make docker`.

## Files

```
neo_erp/
  config.py            settings from environment variables (.env)
  db.py                engine and sessions
  models.py            tables: ERP records, approvals, agent runs and steps
  schemas.py           HTTP request bodies
  seed.py              sample customers, products and 30 days of sales
  logging_config.py    JSON logs
  main.py              FastAPI app and error handling
  web/                 a one-page front end at /ui/ (plain HTML, CSS, JS; no build step)
  services/            business rules (no AI)
    inventory.py       products, stock, availability, sales pace, reorders
    sales.py           customers, orders, confirm (all-or-nothing)
    approvals.py       request and decide approvals (people only)
    workflows.py       "draft for approval" use cases called by write tools
    errors.py          business errors
  api/
    erp.py             /products, /customers, /sales-orders
    agent.py           /agent/runs, /approvals
  agent/
    scope.py           permissions as record:action, bound per run
    tools.py           typed tools over the service layer
    runner.py          the run loop: limits, checks, audit, hand-off
    llm.py             provider-agnostic interface; Anthropic and OpenAI-compatible adapters
    retry.py           retries with exponential backoff
    outputs.py         the structured final report
    prompts.py         system prompt and request wrapping
    mock_llm.py        scripted model for tests, rule-based model for mock mode
tests/
  test_business_rules.py
  test_agent.py
  test_api.py
  test_llm_adapters.py
```

## The front end

Open http://localhost:8000 once the app is running (with Docker too, after `docker compose up --build`). One page walks through the whole idea:

1. **Ask the agent** a question in plain words, or pick an example.
2. **What the agent did**: its answer, the limits it used, what it was allowed to touch, and every step it took. Click a step to see its exact input and output.
3. **Waiting for a person**: the drafts the agent made. Only a person can approve or reject them, and the decision is added to the run's steps.
4. **Stock**: the business data the agent works on, so you can watch it change after an approval.

"Acting as" in the top bar is the name recorded on approvals. Try typing `agent:test` there and approving: the API refuses, because agents can never approve.

It is styled with Tradeneo Style Guide 3: blue is something a person does, orange is the agent, and green, amber and red are verdicts.

## Main endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Status and active model provider |
| POST, GET | `/products` | Create and list products |
| GET | `/products/{sku}/stock` | Stock on hand and units in open drafts |
| POST | `/products/{sku}/stock-adjustments` | Receive or adjust stock |
| GET | `/products/{sku}/movements` | Stock movement history |
| POST, GET | `/customers` | Create and list customers |
| POST, GET | `/sales-orders` | Create draft orders and list orders |
| POST | `/sales-orders/{id}/confirm` | A person confirms an order directly |
| POST | `/agent/runs` | Start an agent run (optional `Idempotency-Key` header) |
| GET | `/agent/runs`, `/agent/runs/{id}` | Run history and the full audit trail |
| GET | `/approvals` | Approval queue (filter with `?status=pending`) |
| POST | `/approvals/{id}/approve`, `/approvals/{id}/reject` | A person decides |
