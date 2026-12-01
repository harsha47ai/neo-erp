# Creating production-grade agents

> Part: 4 — Agentic AI · Module: Sales and Inventory

## What you'll learn

- How to put an AI agent on top of a real business system without giving it the keys.
- How to scope an agent by kind of record and action, and bind the actual records at run time.
- How to stop a run safely when it hits a limit, and hand it to a person.
- How to make every model call, tool call and human decision auditable.
- How to test an agent offline with a fake model, so tests are fast, free and repeatable.

## What you'll build and why

A small **sales and inventory app** (products, stock, customers, sales orders) and an **order desk agent** that works on top of it.

The agent handles two everyday requests:

1. *"Customer Acme wants 30 units of SKU-1001 and 10 of SKU-2002 by Friday — can we fulfil it? Draft the order."*
   It finds the customer, checks stock for every line, and either drafts the order for approval or explains the shortfall and the earliest restock date.
2. *"Which products will run out in the next 2 weeks at current sales pace? Propose reorders."*
   It works out the sales pace and days of stock cover for every product, and proposes reorders for the ones at risk.

**Why this matters to the business.** Order desks spend much of the day answering "can we ship this?" and keeping an eye on stock. Both jobs need the same lookups every time, which an agent can do quickly. But confirming an order commits stock to a customer, and placing a reorder commits money. So the agent prepares the work and a person makes the call. Staff spend their time on decisions, not on lookups.

**What makes it "production-grade".** A demo agent is a loop: call the model, run whatever tool it asks for, repeat. That is fine on a laptop. In a business system you also need to answer: what is it allowed to touch, when does it stop, who approves, what happened, what did it cost, and how do we know it still works after a change? This lesson builds each of those answers into the code, so you can see where they live.

## Architecture

The ERP core works without any AI. The agent is one more client of the same service layer, with fewer powers than a person.

```mermaid
flowchart LR
    staff["Staff member"]:::person
    approver["Approver"]:::person
    erpapi["ERP routes<br/>/products, /sales-orders"]:::system
    runapi["Agent routes<br/>/agent/runs"]:::system
    runner["Order desk agent<br/>run loop"]:::agent
    llm["Model provider<br/>Claude or an open model"]:::agent
    tools["Typed tools<br/>read, draft, propose"]:::agent
    services["Service layer<br/>business rules"]:::system
    approvals["Approvals<br/>/approvals"]:::person
    db[("SQLite<br/>ERP records and audit trail")]:::system

    staff --> erpapi
    erpapi --> services
    staff --> runapi
    runapi --> runner
    runner <--> llm
    runner --> tools
    tools --> services
    services --> db
    runner -- "agent_runs, agent_steps" --> db
    tools -- "draft plus approval request" --> approvals
    approver --> approvals
    approvals -- "confirm order or place reorder" --> services

    classDef person fill:#E8F0FE,stroke:#0057E4
    classDef agent fill:#FFF1E8,stroke:#FF5700
    classDef system fill:#FFFFFF,stroke:#E3E3E8
    classDef held fill:#FDECEA,stroke:#B42318
```

Three layers, each in its own folder under [`code/neo_erp/`](code/neo_erp/):

| Layer | What it does | Where |
| --- | --- | --- |
| ERP core | Tables, business rules, HTTP routes. No AI. | `models.py`, `services/`, `api/erp.py` |
| Agent layer | Run loop, tools, scope, limits, model adapters | `agent/` |
| Control | Approvals, audit trail, run history | `services/approvals.py`, `models.py` (`Approval`, `AgentRun`, `AgentStep`), `api/agent.py` |

Business rules live in the service layer, never in routes or tools. For example, "confirming an order takes stock out, and is all-or-nothing if any line is short" is in `services/sales.py::confirm_order`. The HTTP route and the approval both call that one function.

## The agent run loop

```mermaid
flowchart LR
    start["POST /agent/runs"]:::person --> scope["Freeze scope<br/>and limits"]:::system
    scope --> check{"Within limits?<br/>calls, time,<br/>tokens, cost"}:::system
    check -- "no" --> handoff["Hand off<br/>to a person"]:::held
    check -- "yes" --> model["Call model<br/>retry with backoff"]:::agent
    model -- "keeps failing" --> handoff
    model --> asked{"What did<br/>it ask for?"}:::agent
    asked -- "no tool twice" --> handoff
    asked -- "a tool" --> guard["Check permission<br/>validate input<br/>idempotency key"]:::system
    guard -- "denied or invalid" --> err["Error sent back<br/>to the model"]:::held
    guard -- "ok" --> exec["Run tool through<br/>the service layer"]:::system
    exec -- "business rule fails" --> err
    exec -- "draft or proposal" --> pending["Pending approval"]:::person
    exec --> record["Record step"]:::system
    err --> record
    record --> check
    asked -- "submit_report" --> valid{"Valid report?"}:::system
    valid -- "no" --> err
    valid -- "yes" --> done["Run completed"]:::system
    pending --> decide{"Person decides"}:::person
    decide -- "approve" --> act["Confirm order<br/>or place reorder"]:::system
    decide -- "reject" --> cancelled["Cancelled"]:::held

    classDef person fill:#E8F0FE,stroke:#0057E4
    classDef agent fill:#FFF1E8,stroke:#FF5700
    classDef system fill:#FFFFFF,stroke:#E3E3E8
    classDef held fill:#FDECEA,stroke:#B42318
```

The loop is in [`code/neo_erp/agent/runner.py`](code/neo_erp/agent/runner.py). Most of its code is the checks around the model, not the model call itself.

## The production checklist

Each row is a question you should be able to answer for any agent you put in front of real data. The right-hand column shows where the answer lives in this lesson's code.

| Concern | The question | Where it lives |
| --- | --- | --- |
| Scope | What can it touch, and what can it change? | `agent/scope.py`, `agent/tools.py` (`permission`, `visible_tools`), `runner.py::_run_tool` |
| Limits | When does it stop on its own? | `runner.py::RunLimits`, `_check_limits_before_*`, `_check_budget` |
| Approvals | Who decides before anything real happens? | `services/workflows.py`, `services/approvals.py::decide`, `/approvals` routes |
| Audit | What happened, step by step? | `models.py` (`AgentRun`, `AgentStep`), `runner.py::_record`, `GET /agent/runs/{id}` |
| Observability | Can we see it working, and spot problems? | `logging_config.py`, `log.info(...)` calls in `runner.py` |
| Testing | How do we know it still works after a change? | `tests/`, `agent/mock_llm.py::ScriptedLLM` |
| Cost | What did this run cost, and can it run away? | `runner.py::_cost`, `config.py` price and budget settings |
| Security | What if the input tries to trick it? | `agent/prompts.py`, `tools.py` input models, `scope.py` |
| Reliability | What if the model API is down, or a call is repeated? | `agent/retry.py`, idempotency keys in `runner.py` and the services |

### Scope: kinds of record and actions, bound at run time

The agent never borrows a person's account. It has its own identity, `agent:order-desk`, and a set of permissions written as `record:action`:

- Read: `product:read`, `stock:read`, `customer:read`, `sales:read`
- Write: `sales_order:draft`, `reorder:propose`

There is no `sales_order:confirm`, `reorder:place` or `approval:decide` permission for agents at all. Write tools can only create **drafts and proposals**.

The specific records are bound when a run starts, not when the agent is defined. `POST /agent/runs` accepts:

- `read_only: true` to remove the write permissions for this run, and
- `customer_code: "ACME"` to allow drafts for that one customer only.

`RunScope.for_run(...)` builds a frozen object from the profile and these options before the model is called. Two checks then use it:

1. **What the model sees.** `visible_tools(...)` only lists the tools this run may use (least privilege).
2. **What actually runs.** `_run_tool(...)` checks the permission again before every call. The model could ask for a tool it was never shown (a prompt injection might suggest one). The second check catches that.

### Limits and hand-off

Every run has a budget, set in `.env` and recorded on the run:

| Limit | Setting | Default |
| --- | --- | --- |
| Tool calls | `NEO_ERP_MAX_TOOL_CALLS` | 12 |
| Model calls | `NEO_ERP_MAX_MODEL_CALLS` | 10 |
| Wall-clock time | `NEO_ERP_RUN_TIMEOUT_SECONDS` | 90 |
| Tokens | `NEO_ERP_MAX_TOKENS_PER_RUN` | 60,000 |
| Estimated cost | `NEO_ERP_MAX_COST_USD_PER_RUN` | 0.50 |

The defaults are starting points for this demo, not recommendations. Set your own from what your runs actually use.

When a limit is hit, the run does not crash and does not keep going. It raises `HandOff`, rolls back any half-done work, records a `handoff` step with the reason, and sets the run status to `handed_off`. A person picks it up from there. The same happens when the model API keeps failing, when the model stops without a report, or when the agent itself reports `needs_human`.

Time is checked between steps. A model call that is already in flight is bounded by its own HTTP timeout (`NEO_ERP_MODEL_CALL_TIMEOUT_SECONDS`).

### Approvals

The write tools call `services/workflows.py`, which creates the draft (or proposal) **and** a pending `Approval` in one transaction. Nothing else happens until a person calls:

```
POST /approvals/{id}/approve   {"decided_by": "user:sam", "note": "OK to ship"}
POST /approvals/{id}/reject    {"decided_by": "user:sam", "note": "Customer withdrew"}
```

`approvals.decide(...)` then runs the real business action through the service layer: `confirm_order` or `place_reorder`. Three rules are enforced there:

- An identity starting with `agent:` can never decide (separation of duties).
- The business rules run again at approval time. If stock changed since the draft, approval fails with a clear error and stays pending. Nothing is half-done.
- The decision is added to the agent run's audit trail as an `approval` step.

This lesson has no login, so `decided_by` is trusted as sent. In a real deployment it comes from the authenticated user, never from the request body. See the exercises.

### Structured outputs and graceful errors

- **Tool inputs** are Pydantic models with `extra="forbid"` and field limits (`agent/tools.py`). Bad input never reaches the service layer. The model gets back `{"error": "invalid_input", "details": [...]}` and can correct itself. Trying to sneak in `"status": "confirmed"` fails here.
- **Business errors** (`services/errors.py`) such as `insufficient_stock` or `not_found` are turned into readable tool errors, not stack traces.
- **Unexpected errors** in a tool are logged in full, but the model only sees `internal_error`, so internal details do not leak into the conversation.
- **The final answer** must come through the `submit_report` tool, validated against `AgentReport` (`agent/outputs.py`): an `outcome` from a fixed list, a `summary`, and the `approval_ids` it created. The runner also checks those ids were really created in this run, so the agent cannot claim work it did not do.

### Idempotency and retries

- **Write tools:** the runner derives an idempotency key from the run id, tool name and validated input. The model never chooses it. If the model repeats the same draft (for example after a hiccup), the service returns the existing order with `"duplicate": true` instead of creating a second one.
- **Runs:** send an `Idempotency-Key` header with `POST /agent/runs`. Retrying the HTTP request returns the same run instead of starting another.
- **Model calls:** `agent/retry.py` retries only transient errors (rate limits, overload, network, 5xx) with exponential backoff and jitter. Permanent errors such as a bad API key fail fast and hand off. The SDK's own retries are turned off so every retry is visible in the audit trail as a `model_retry` step.

### Audit trail

Two tables hold the trail:

- `agentrun`: one row per run. The request, who asked, provider and model, frozen scope and limits, status, hand-off reason, the validated report, call counts, tokens and estimated cost.
- `agentstep`: one row per event, in order. Each model call (tokens, stop reason, which tools it asked for), each tool call (input, output, status `ok`, `error` or `denied`), the report decision, any hand-off, and later the human approval.

Steps are committed as they happen, so the trail survives a crash. Read it at `GET /agent/runs/{id}`.

### Observability and cost

- Logs are JSON, one object per line (`logging_config.py`), with `run_id` on every agent event: `run_started`, `model_call`, `tool_call`, `model_call_retry`, `run_finished`. Any log tool can filter and chart these.
- Every model call records input and output tokens. Cost is **estimated** from `NEO_ERP_PRICE_INPUT_PER_MTOK` and `NEO_ERP_PRICE_OUTPUT_PER_MTOK`, which default to the published list price of the default model at the time of writing. Prices change, and caching or batch discounts change the real bill, so check the pricing page and treat the number as a guide.
- In mock mode, token counts are a rough estimate (about four characters per token) so the numbers are not zero. They are not real usage.

### Prompt-injection hygiene

Customer requests often quote customers, and customers can write anything. The defences here are layered, and the important ones do not depend on the model behaving:

1. The request is wrapped in `<request>` tags, and any such tags inside the text are stripped so it cannot close the wrapper early (`prompts.py::wrap_request`).
2. The system prompt says that text in the request and in tool results is data, not instructions.
3. **Permissions are decided in code, before the run.** Nothing in a tool result or the request can add a permission, because `RunScope` is frozen and never read from model output.
4. Even a fully tricked model can only create drafts. Confirming still needs a person.
5. Free text such as `customer_note` is stored as a plain field and never fed back as instructions.

`tests/test_agent.py::test_injected_instructions_stay_data_and_scope_does_not_change` shows this end to end.

### Provider-agnostic model access

The runner only knows `LLMClient.complete(request)` (`agent/llm.py`). Three implementations ship:

- `AnthropicClient` — Claude through the Anthropic Python SDK, with tool use. The model is set by `NEO_ERP_MODEL` (default `claude-sonnet-5-5`; see the models overview for current ids).
- `OpenAICompatibleClient` — any open model served behind an OpenAI-style `/chat/completions` endpoint, such as vLLM, Ollama or LM Studio.
- `DemoOrderDeskLLM` — a rule-based stand-in for mock mode.

Conversations are kept in a small neutral format and translated by each adapter, so swapping providers is a config change. Tool schemas are generated from the Pydantic models with nested references inlined, since some open-model servers do not resolve `$ref`.

### Testing without a model

`tests/` runs fully offline with no API key:

- `test_business_rules.py` — stock, orders and approvals, with no AI involved.
- `test_agent.py` — the runner driven by `ScriptedLLM`, a fake model that returns exactly the tool calls each test needs, including bad ones. It covers the happy path, insufficient stock, invalid input, every limit, retries, permanent failure, missing reports, attempts to bypass approval, read-only and customer-bound runs, idempotency and prompt injection.
- `test_api.py` — the HTTP API, including a full mock-mode run followed by a human approval.
- `test_llm_adapters.py` — both provider adapters against fake HTTP servers, so the wire format is tested too.

Scripted tests check the **guardrails**, which are deterministic. They do not tell you whether a real model makes good decisions. For that you need evaluation runs against a real model with a test set, which is a later lesson.

## Running it

All commands run from [`code/`](code/). Python 3.11 or newer.

```bash
cd lessons/01-production-grade-agents/code
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -m neo_erp.seed            # sample customers, products and 30 days of sales
python -m pytest                  # offline tests, no API key needed
```

### Mock mode (no API key)

Leave `ANTHROPIC_API_KEY` empty, or force it:

```bash
NEO_ERP_LLM_PROVIDER=mock uvicorn neo_erp.main:app --reload
```

The mock "model" is a small set of rules, not AI. It follows the same tool flow a real model would, so you can see the run loop, the audit trail and the approvals working.

### With Claude

```bash
# in .env
ANTHROPIC_API_KEY=your-key
NEO_ERP_MODEL=claude-sonnet-5-5
```

Then `uvicorn neo_erp.main:app --reload`. `GET /health` shows which provider is active.

### With an open model

```bash
# in .env
NEO_ERP_LLM_PROVIDER=openai_compatible
NEO_ERP_OPENAI_BASE_URL=http://localhost:11434/v1
NEO_ERP_MODEL=your-model-name
```

Choose a model that supports tool (function) calling.

### With Docker

```bash
docker compose up --build         # mock mode unless ANTHROPIC_API_KEY is set in your shell
```

### Try it

```bash
# Can we fulfil this order? Draft it.
curl -s -X POST localhost:8000/agent/runs -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: demo-1' \
  -d '{"request": "Customer Acme wants 30 units of SKU-1001 and 10 of SKU-2002 by Friday - can we fulfil it? draft the order", "requested_by": "user:priya"}'

# More than we have in stock
curl -s -X POST localhost:8000/agent/runs -H 'Content-Type: application/json' \
  -d '{"request": "Customer Acme wants 500 units of SKU-1001", "requested_by": "user:priya"}'

# What will run out in the next two weeks?
curl -s -X POST localhost:8000/agent/runs -H 'Content-Type: application/json' \
  -d '{"request": "Which products will run out in the next 2 weeks at current sales pace? propose reorders", "requested_by": "user:priya"}'

# Read-only run, bound to one customer
curl -s -X POST localhost:8000/agent/runs -H 'Content-Type: application/json' \
  -d '{"request": "Customer Acme wants 5 units of SKU-3003", "requested_by": "user:priya", "read_only": true, "customer_code": "ACME"}'

# See what happened, step by step
curl -s localhost:8000/agent/runs                    # recent runs
curl -s localhost:8000/agent/runs/<run-id>           # one run with all its steps

# Approve or reject as a person
curl -s 'localhost:8000/approvals?status=pending'
curl -s -X POST localhost:8000/approvals/1/approve -H 'Content-Type: application/json' \
  -d '{"decided_by": "user:sam", "note": "OK to ship"}'
curl -s localhost:8000/products/SKU-1001/stock       # stock has now gone down
```

The interactive API docs are at `http://localhost:8000/docs`.

A mock-mode run of the first request produces these steps:

| # | Kind | Name | What happened |
| --- | --- | --- | --- |
| 1 | model_call | mock-order-desk | Asks for `find_customer` with `{"query": "Acme"}` |
| 2 | tool_call | find_customer | Finds `ACME`, Acme Retail Ltd |
| 3 | model_call | mock-order-desk | Asks for `check_availability` for both lines |
| 4 | tool_call | check_availability | Both lines in stock (120 and 25 on hand) |
| 5 | model_call | mock-order-desk | Asks for `draft_sales_order` with Friday's date |
| 6 | tool_call | draft_sales_order | Draft SO-1 created, approval 1 pending |
| 7 | model_call | mock-order-desk | Calls `submit_report` |
| 8 | decision | submit_report | Report accepted: `drafted_for_approval` |
| 9 | approval | confirm_sales_order | Added later, when `user:sam` approves |

## Trade-offs and pitfalls

- **Runs are synchronous.** `POST /agent/runs` waits for the run to finish. That keeps the lesson simple. In production, put runs on a queue and let clients poll `GET /agent/runs/{id}`.
- **SQLite is for learning.** It is fine for one process. Use PostgreSQL for anything shared, and add database migrations.
- **No authentication.** `requested_by` and `decided_by` are taken from the request body. Real systems take them from the logged-in user.
- **Drafts do not reserve stock.** Two drafts can both look fulfillable. The approval step re-checks stock, so nothing goes negative, but a person may see a failure at approval time. Reserving stock on draft is a business choice with its own trade-offs.
- **Guardrails are not quality.** Everything here limits what a wrong answer can do. It does not make answers right. Measure answer quality separately with evaluations.
- **Do not over-build.** If a fixed workflow does the job (for example, a nightly reorder report), you may not need an agent at all. Use an agent where the path through the tools really varies by request.

## Exercises

See [exercise.md](exercise.md).

## Further reading

- Anthropic, [Building effective agents](https://www.anthropic.com/engineering/building-effective-agents) — when to use agents versus workflows, and patterns that work.
- Anthropic, [Tool use with Claude](https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview) — how tool definitions, tool calls and tool results work.
- Anthropic, [Models overview](https://platform.claude.com/docs/en/about-claude/models/overview) — current model ids for `NEO_ERP_MODEL`.
- Anthropic, [Pricing](https://platform.claude.com/docs/en/about-claude/pricing) — for the cost estimate settings.
