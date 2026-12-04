# Neo ERP

An agentic-first, open-source ERP. Agents are first-class users of the system: they read data, propose actions and carry out routine work, while people approve anything with real impact.

> Status: early. Sales and inventory work today with an order desk agent on top, and procurement (suppliers and purchase orders) has its core service. Other modules are planned; see [docs/modules.md](docs/modules.md).

## Features

- **Sales and inventory core.** Products, stock movements, customers and sales orders, with business rules in a service layer that has no AI in it.
- **Order desk agent.** Answers questions and drafts orders using typed tools over the service layer.
- **Scoped permissions.** Each agent run is bound to an explicit set of `record:action` permissions.
- **Human approvals.** Agents draft; only a person can approve or reject. The API refuses approvals from agent actors.
- **Audit trail.** Every agent run, step, tool call and decision is stored and can be inspected.
- **MCP server.** The same tools, permissions and approvals, plus procurement, for Claude Desktop, Claude Code or any MCP client.
- **Procurement core.** Suppliers and purchase orders with a status life cycle where agents propose and people approve. See [docs/procurement.md](docs/procurement.md).
- **Append-only audit log.** Every procurement change is recorded in the same transaction, and a PostgreSQL trigger blocks edits and deletes.
- **Run limits.** Caps on tool calls, model calls, tokens, cost and wall-clock time per run.
- **Model-agnostic.** Anthropic, any OpenAI-compatible endpoint (vLLM, Ollama, LM Studio), or an offline mock model for development and tests.
- **No-build web UI.** A three-column order desk at `/ui/`, plain HTML, CSS and JavaScript.

## Quick start

### Docker

```bash
cp .env.example .env     # add ANTHROPIC_API_KEY, or leave it empty for mock mode
docker compose up --build
```

This starts PostgreSQL, applies migrations, loads sample data, and starts the Command Centre (every product in one container) and the event worker. Open http://localhost:8000 for the order desk and http://localhost:8000/docs for the API.

Each product also has its own image. `docker compose --profile products up --build` starts every product in its own container as well. See [docs/setup/docker.md](docs/setup/docker.md).

### Local Python

Requires Python 3.11 or newer.

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
python -m neo_erp.seed
uvicorn neo_erp.main:app --reload
```

This uses SQLite and covers sales, inventory and the agent. Procurement needs PostgreSQL; see [docs/procurement.md](docs/procurement.md).

Or with `make`: `make install`, `make test`, `make run-mock`, `make run`, `make docker`.

## Configuration

All settings come from environment variables or a `.env` file in the repository root. See [.env.example](.env.example) for the full list.

| Variable | Default | Purpose |
| --- | --- | --- |
| `NEO_ERP_LLM_PROVIDER` | `auto` | `auto`, `anthropic`, `openai_compatible` or `mock`. `auto` uses Anthropic when a key is set, otherwise the mock. |
| `ANTHROPIC_API_KEY` | empty | Anthropic API key. |
| `NEO_ERP_MODEL` | `claude-sonnet-5-5` | Model id for the chosen provider. |
| `NEO_ERP_DATABASE_URL` | `sqlite:///./neo_erp.db` | Database URL. Docker Compose sets it to its PostgreSQL service. |
| `NEO_ERP_PRODUCTS` | `all` | Which products this process serves: `all` (the Command Centre) or a list such as `sales,procurement`. |
| `NEO_TEST_DATABASE_URL` | `postgresql+psycopg://neo:neo@localhost:5432/neo_erp_test` | Database for the PostgreSQL tests. The migration tests also create `neo_erp_migrations` next to it. |

## Project layout

```
neo_erp/
  config.py            settings from environment variables (.env)
  db.py                engine and sessions
  models.py            tables: ERP records, approvals, agent runs and steps
  schemas.py           HTTP request bodies
  seed.py              sample customers, products and 30 days of sales
  logging_config.py    JSON logs
  main.py              FastAPI app for the selected products, error handling, request ids
  platform/            product registry, document numbering, event outbox and worker
  mcp_server.py        the agent tools as an MCP server (python -m neo_erp.mcp_server)
  web/                 the order desk UI at /ui/ (no build step)
  services/            business rules (no AI)
    inventory.py       products, stock, availability, sales pace, reorders
    sales.py           customers, orders, confirm (all-or-nothing)
    approvals.py       request and decide approvals (people only)
    workflows.py       "draft for approval" use cases called by write tools
    errors.py          business errors
  api/
    erp.py             /products, /customers, /sales-orders
    agent.py           /agent/agents, /agent/model-check, /agent/runs, /approvals
    audit.py           /audit-log (read only)
    deps.py            database session and acting identity
  common/              audit log, actors, errors, model base for migrated tables
  procurement/         suppliers and purchase orders (models, schemas, service, api, seed)
  approvals/           approval queue for purchase orders (/approval-queue)
  agent/
    scope.py           permissions as record:action, bound per run
    tools.py           typed tools over the service layer
    runner.py          the run loop: limits, checks, audit, hand-off
    llm.py             provider interface; Anthropic and OpenAI-compatible adapters
    retry.py           retries with exponential backoff
    outputs.py         the structured final report
    prompts.py         system prompt and request wrapping
    mock_llm.py        scripted model for tests, rule-based model for mock mode
migrations/            Alembic migrations (procurement and the audit log)
tests/                 test suite (no API key needed); tests/procurement/, tests/platform/ and tests/migrations/ need PostgreSQL
docs/                  architecture, modules, procurement
```

## The order desk UI

The page at `/ui/` has three columns:

- **Sidebar.** "Waiting for a person" is the home view. Under "Tables" there is one table per kind of record: products and stock, customers, sales orders, approvals and agent runs.
- **Business data.** The home view lists the agent's drafts with Approve and Reject, plus current stock.
- **Agent panel.** Ask in plain words or pick an example, then see the answer, the limits used, the permissions granted and every step. Click a step to see its exact input and output.

"Acting as" in the top bar is the name recorded on approvals. Names starting with `agent:` are refused, because agents can never approve.

Colours are deliberate: blue is something a person does, orange is the agent, and green, amber and red are verdicts.

## MCP server

Neo ERP also runs as a [Model Context Protocol](https://modelcontextprotocol.io) server, so Claude Desktop, Claude Code or any other MCP client can use it with its own model.

It serves the order desk agent's tools plus procurement, with the same definitions, permissions and checks (`neo_erp/mcp_server.py` calls the same `tools.execute_tool` as the agent runner):

| Tool | Access |
| --- | --- |
| `find_customer`, `search_products`, `get_stock`, `check_availability`, `sales_velocity` | Read only |
| `draft_sales_order` | Creates a draft order and a pending approval |
| `propose_reorder` | Creates a reorder proposal and a pending approval |
| `search_suppliers`, `get_supplier`, `list_purchase_orders` | Read only (PostgreSQL only) |
| `draft_purchase_order` | Creates a purchase order in `pending_approval` and puts it in the approval queue. Orders over 25,000 are refused (PostgreSQL only) |

No tool confirms an order, places a reorder, approves a purchase order or decides an approval. A person does that in Neo ERP: sales drafts and reorders under Approvals, purchase orders in the approval queue (`/approval-queue`). Every draft records `agent:mcp` as the requester, and procurement changes also land in the audit log.

The procurement tools appear only when the database is PostgreSQL, since procurement's tables come from the Alembic migrations (see [docs/procurement.md](docs/procurement.md)). On SQLite the server offers the sales and inventory tools alone.

Each client session is stored as one agent run (agent `mcp`), with every tool call as a step. It appears under Agent runs and on the Agents screen.

### Settings

| Variable | Default | Purpose |
| --- | --- | --- |
| `NEO_ERP_DATABASE_URL` | `sqlite:///./neo_erp.db` | Use the same database as the web app. Give an absolute path, since clients start the server from their own folder. |
| `NEO_ERP_MCP_READ_ONLY` | `false` | `true` hides and refuses every write tool. |
| `NEO_ERP_MCP_CUSTOMER_CODE` | empty | Only allow sales order drafts for this one customer. |
| `NEO_ERP_MCP_REQUESTED_BY` | `mcp-user` | The person shown on the run, for the audit trail. |
| `NEO_ERP_MCP_MAX_TOOL_CALLS` | `200` | Tool calls per session. Start a new session to reset. |

### Connect Claude Desktop

Add this to `claude_desktop_config.json` (Settings, Developer, Edit Config) and restart Claude Desktop. Replace `/path/to/neo-erp` with your clone. On Windows, use the full path to `.venv\Scripts\python.exe` and double the backslashes.

```json
{
  "mcpServers": {
    "neo-erp": {
      "command": "/path/to/neo-erp/.venv/bin/python",
      "args": ["-m", "neo_erp.mcp_server"],
      "env": {
        "PYTHONPATH": "/path/to/neo-erp",
        "NEO_ERP_DATABASE_URL": "sqlite:////path/to/neo-erp/neo_erp.db"
      }
    }
  }
}
```

On Windows the database URL looks like `sqlite:///C:/path/to/neo-erp/neo_erp.db`.

### Connect Claude Code

From the repository root, with the virtual environment active:

```bash
claude mcp add neo-erp \
  --env PYTHONPATH="$PWD" \
  --env NEO_ERP_DATABASE_URL="sqlite:///$PWD/neo_erp.db" \
  -- "$(which python)" -m neo_erp.mcp_server
```

Then run `/mcp` in Claude Code to check that `neo-erp` is connected.

### With Docker

If the app runs with `docker compose up`, the client can start the server inside the running container, against the same database:

```json
{
  "mcpServers": {
    "neo-erp": {
      "command": "docker",
      "args": ["compose", "-f", "/path/to/neo-erp/docker-compose.yml", "exec", "-T", "command", "python", "-m", "neo_erp.mcp_server"]
    }
  }
}
```

### Try it

Ask the client something like "What's running low? Propose reorders for anything that runs out in the next two weeks." or "Draft a purchase order to Paper Co for 4 boxes of copy paper at 21.50 each." Then approve or reject what it drafted in the web UI or the approval queue.

## API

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
| GET | `/agent/agents` | Each agent, its model, its tools (with the definition the model sees) and permissions |
| POST | `/agent/model-check` | Send one tiny request to the model to prove it is live. Never returns the API key |
| GET | `/approvals` | Approval queue (filter with `?status=pending`) |
| POST | `/approvals/{id}/approve`, `/approvals/{id}/reject` | A person decides |
| GET, POST | `/procurement/suppliers` | List or create suppliers |
| GET, POST | `/procurement/purchase-orders` | List or create purchase orders |
| POST | `/procurement/purchase-orders/{id}/submit`, `/approve`, `/reject`, `/cancel` | Move a purchase order through its life cycle |
| GET | `/approval-queue`, `/approval-queue/{id}` | Purchase orders waiting for a person |
| POST | `/approval-queue/{id}/decision` | A person approves (optionally with edits) or rejects |
| GET | `/audit-log` | Read audit entries, newest first |

Interactive docs are at `/docs` while the app is running.

## Architecture and roadmap

See [docs/architecture.md](docs/architecture.md) for the design, [docs/modules.md](docs/modules.md) for planned modules and [docs/procurement.md](docs/procurement.md) for procurement.

1. Sales and inventory with an order desk agent. *(done)*
2. Procurement module with an append-only audit log and a purchase order approval queue. *(in progress)*
3. Tools exposed through the Model Context Protocol (MCP). *(done)*
4. Document search (RAG) to ground agent answers.
5. More modules: finance, supply chain and trade, HR, compliance.
6. Evaluation, monitoring, guardrails and deployment.

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

Licensed under the Apache License 2.0. See [LICENSE](LICENSE).
