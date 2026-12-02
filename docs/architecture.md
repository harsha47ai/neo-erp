# Architecture

> Status: proposed. Nothing here is final. Technology choices are marked "proposed" and will be confirmed (or changed) as the code is built.

## Goals

- A dependable system of record that people and agents can both use.
- Agents that act only through well-defined tools, with clear permissions.
- People stay in control of high-impact decisions.
- Every action is traceable.
- Simple enough to run locally with one command.

## Overview

```mermaid
flowchart LR
    user["People<br/>(web app)"]
    approvals["Approval queue<br/>(human-in-the-loop)"]

    subgraph agents["Agent layer"]
        orchestrator["Agent runtime"]
        mcp["MCP tool server"]
        rag["Document search (RAG)"]
        guard["Guardrails"]
    end

    subgraph core["Core ERP services"]
        fin["Finance"]
        proc["Procurement"]
        inv["Inventory"]
        sales["Sales and CRM"]
        scm["Supply chain and trade"]
        hr["HR"]
        comp["Compliance"]
    end

    db[("ERP database")]
    vec[("Document index")]
    docs["Company documents"]
    audit[("Audit log")]
    llm["Model gateway"]

    user --> core
    user --> approvals
    user --> orchestrator
    orchestrator --> guard
    guard --> mcp
    orchestrator --> rag
    orchestrator --> llm
    mcp --> core
    mcp --> approvals
    approvals --> core
    rag --> vec
    docs --> vec
    core --> db
    core --> audit
    orchestrator --> audit
    approvals --> audit

    classDef agent fill:#FFF3E6,stroke:#E8740C,color:#1F2937
    classDef action fill:#E8F0FE,stroke:#1A73E8,color:#1F2937
    classDef neutral fill:#F5F6F8,stroke:#9AA3AF,color:#1F2937
    class orchestrator,mcp,rag,guard agent
    class approvals action
    class user,fin,proc,inv,sales,scm,hr,comp,db,vec,docs,audit,llm neutral
```

In the diagram, orange marks the AI agent and blue marks where a person takes action. Everything else is neutral.

## Components

### Core ERP services

One service per module (finance, procurement, inventory, sales and CRM, supply chain and trade, HR, compliance), sharing a common data model. Each service owns its business rules and exposes an API. Agents never write to the database directly.

- Proposed: Python with FastAPI for services.
- Proposed: PostgreSQL as the main database.

### Agent layer

- **Agent runtime** — runs agents, manages conversations and plans, and calls tools.
- **MCP tool server** — exposes core ERP operations (for example "create purchase order draft", "get stock level") as Model Context Protocol tools, each with a description, input schema and required permission.
- **Guardrails** — checks inputs and outputs: permission checks, limits (for example spend thresholds), prompt-injection filters and output validation.
- **Model gateway** — one place to call language models, so models can be swapped, costs tracked and prompts versioned.

- Proposed: Python agent runtime, model-agnostic.
- Proposed: the official MCP SDKs for the tool server.

### Human-in-the-loop approvals

Agents propose; people decide. Any action that moves money, commits the company to a third party or changes master data goes to an approval queue. A person can approve, edit or reject, and the agent is told the outcome.

Low-risk, read-only or easily reversible actions can be allowed without approval, configured per tool and per role.

### Audit log

An append-only record of every action by a person or agent: who or what acted, which tool, inputs, outputs, approval decisions and timestamps. Used for compliance, debugging and evaluating agents.

- Proposed: an append-only table in PostgreSQL to start.

### Document search (RAG)

Company documents (policies, contracts, manuals, procedures) are split, embedded and indexed so agents can search them and cite sources in their answers. Access controls on documents carry through to search results.

- Proposed: pgvector in PostgreSQL to start, to keep the setup simple.

### Web app

A simple interface for people to use the ERP, chat with agents and work through the approval queue.

- Proposed: a TypeScript front end (React or Next.js).

## Products, schemas and containers

Neo ERP is one codebase that ships as several products. The registry in [`neo_erp/platform/products.py`](../neo_erp/platform/products.py) lists them in build order: Inventory, Sales, Procurement, Finance and Accounting, CRM, HR and Manufacturing.

- **Code.** Each product is a package, `neo_erp/<product>/`. Shared pieces live in `neo_erp/platform/` (registry, document numbering, event outbox, worker), `neo_erp/common/` (audit log, actors, errors) and `neo_erp/approvals/` (approval queue).
- **Data.** One PostgreSQL database with one schema per product plus `platform`. A product writes only its own schema. See [ADR 0002](adr/0002-schema-per-product.md).
- **Events.** A product tells others what happened through `platform.outbox_event`; the worker delivers events to handlers. See [ADR 0003](adr/0003-outbox-events.md).
- **Containers.** `NEO_ERP_PRODUCTS` decides which products a process serves. The Command Centre serves all of them; each product also has its own image. See [ADR 0004](adr/0004-one-image-per-product.md) and [setup/docker.md](setup/docker.md).
- **One repository** for all of it: [ADR 0001](adr/0001-one-repository.md).

## Request flow example

A buyer asks: "Reorder the items that will run out next week."

1. The agent runtime receives the request and checks the user's role.
2. It calls the `get_low_stock_forecast` tool (inventory service) through MCP.
3. It searches the purchasing policy (RAG) for approved suppliers and limits.
4. It calls `create_purchase_order_draft` (procurement service). The guardrails see this commits spend, so the draft goes to the approval queue.
5. The buyer reviews, edits a quantity and approves.
6. The procurement service creates the order. Every step is written to the audit log.

## Open questions

- Monorepo per module or one service with modules to start? (Decided: one repository, a package and schema per product, an image per product. See [docs/adr](adr/README.md).)
- Which evaluation framework to use for agent tests.
- How to unify the two approval flows (sales drafts and purchase orders) and the two audit trails (agent run steps and `audit_log`).
- Moving sales and inventory onto Alembic migrations as well.
