# Neo ERP

An agentic-first, open-source ERP, built in public to teach enterprise AI one module at a time.

> Status: early. Two runnable pieces so far: [lesson 01, creating production-grade agents](lessons/01-production-grade-agents/), a small sales and inventory app with an order desk agent, and the [core service](core/README.md), procurement (suppliers and purchase orders) with an append-only audit log, started with `docker compose up --build`. The rest of the folders, guides and architecture show where the project is heading.

## What Neo ERP is

Neo ERP is an enterprise resource planning system designed from day one around AI agents. It covers the everyday work of a business (finance, procurement, inventory, sales, supply chain, people and compliance), and every module comes with an agent layer that can read data, propose actions and carry out routine work under human supervision.

It is also a teaching project. Every concept in the enterprise AI curriculum gets three things in this repo:

1. **Working code** — a small, real feature inside the ERP that uses the concept.
2. **A practical business purpose** — why a company would want it, and what it changes for the people doing the work.
3. **A guide** — a plain-English walkthrough of the concept, the design choices and the trade-offs.

## Why agentic-first

Most ERPs were built as systems of record: forms, tables and reports that people operate by hand. AI is usually added later as a chat window on the side.

Neo ERP takes the opposite approach. The core services are still a reliable system of record, but they are designed to be used by agents as well as people:

- Every business operation is exposed as a well-described tool an agent can call.
- Agents work inside clear permissions and hand decisions to people when the stakes are high.
- Every agent action is logged, explainable and reversible where possible.
- Company documents (policies, contracts, manuals) are searchable so agents can ground their answers.

The aim is to show what an ERP looks like when agents are first-class users, not an afterthought.

## Who it's for

- **Enterprise leaders** who want to see what agentic AI means for real business processes, without the hype.
- **Developers** who want working, readable examples of agents, tool use, MCP, retrieval and guardrails inside a realistic business system.
- **Learners** following the course who want to see each concept applied end to end.

## How the repo maps to the learning path

The course is organised into 12 parts, from strategy and use cases through agents, capabilities, architecture, data, delivery, governance and adoption. Each part maps to something built or documented in Neo ERP.

See [docs/learning-path.md](docs/learning-path.md) for the full map.

## Lessons

| # | Lesson | Part | Module | What you build |
| --- | --- | --- | --- | --- |
| 01 | [Creating production-grade agents](lessons/01-production-grade-agents/) | 4 — Agentic AI | Sales and inventory | A FastAPI sales and inventory app and an order desk agent with scoped tools, run limits, human approvals, an audit trail, cost tracking and offline tests |

## Planned modules

Neo ERP is a generic ERP. Each module has a core service (data, rules, APIs) and an AI agent layer on top.

| Module | Core service | Agent layer (examples) |
| --- | --- | --- |
| Finance and accounting | Ledger, invoices, payments, close | Invoice matching, anomaly flags, close checklist assistant |
| Procurement | Suppliers, requisitions, purchase orders | Quote comparison, PO drafting for approval, supplier Q&A |
| Inventory | Items, stock levels, warehouses, movements | Reorder suggestions, stock discrepancy investigation |
| Sales and CRM | Customers, leads, quotes, orders | Lead summaries, quote drafting, follow-up suggestions |
| Supply chain and trade | Shipments, logistics, trade documents | Shipment status tracking, document checks, delay alerts |
| HR | Employees, leave, onboarding | Policy Q&A, onboarding checklists, leave request triage |
| Compliance | Policies, controls, audit evidence | Control checks, evidence gathering, policy lookups |

See [modules/README.md](modules/README.md) for the placeholders.

## Planned architecture

At a high level:

- **Core ERP services** — one service per module, with a shared data model and APIs.
- **Agent layer** — agents that use the core services as tools, exposed through the Model Context Protocol (MCP).
- **Human-in-the-loop approvals** — agents propose; people approve anything that moves money, commits the company or changes master data.
- **Audit log** — every agent and human action is recorded with who, what, when and why.
- **RAG over company documents** — agents search policies, contracts and manuals to ground their answers.

See [docs/architecture.md](docs/architecture.md) for the proposed design and diagram. All technology choices there are proposals and may change.

## How each lesson folder is laid out

Every lesson lives in `lessons/` and follows the same layout:

```
lessons/
  NN-lesson-name/
    README.md     # concept guide: what, why, how, trade-offs
    code/         # working code for the lesson
    exercise.md   # a hands-on exercise to try yourself
```

A blank copy lives in [lessons/_template/](lessons/_template/). See [lessons/README.md](lessons/README.md) for details.

## Repo layout

```
core/          core ERP service (FastAPI + PostgreSQL): procurement and the audit log
docs/          learning path and architecture
lessons/       one folder per lesson, plus a template (lesson 01 has runnable code)
modules/       ERP module overview and placeholders
```

## Roadmap

1. **Foundations** — repo structure, learning path, architecture, lesson template. *(done)*
2. **First agent** — [lesson 01](lessons/01-production-grade-agents/): a sales and inventory core service with an order desk agent, human approval, audit trail and limits.
3. **Core skeleton** — shared data model across modules, one more core service (procurement), and exposing tools through MCP. *(now: [core/](core/README.md) has procurement and the audit log)*
4. **Documents and RAG** — searching company documents to ground agent answers.
5. **More modules** — inventory, sales and CRM, supply chain and trade, HR, compliance.
6. **Operations** — evaluation, monitoring, guardrails and deployment guides.

The roadmap follows the course; lessons and modules land together.

## Related repos

Neo ERP is the hub. Concepts that don't fit naturally inside an ERP will get their own repos, linked here as they are created.

- [harsha47ai/agentic-ai](https://github.com/harsha47ai/agentic-ai) — code from the earlier agentic AI series.

## Contributing

Contributions, questions and suggestions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

Licensed under the Apache License 2.0. See [LICENSE](LICENSE).

---

Built by Harsha Pasumarthi · Arthashastra Learning
