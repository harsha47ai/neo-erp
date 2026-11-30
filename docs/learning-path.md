# Learning path

The enterprise AI curriculum has 12 parts. This page shows how each part maps to Neo ERP: what gets built, documented or tested in the repo when that part is taught.

Each part produces one or more lessons in [`lessons/`](../lessons/). A lesson always has a concept guide, working code and an exercise.

## 1. Start here

What the course covers, how to use this repo, and what an agentic-first ERP is.

**In Neo ERP:** the README, repo layout, lesson template and a guided tour of the modules. A small "hello agent" example that reads one record from a core service.

## 2. AI strategy

How to decide where AI creates value in an enterprise, how to prioritise, and how to measure outcomes.

**In Neo ERP:** a use-case scoring sheet applied to the ERP modules, explaining why some agents are built first. Each module's README states the business outcome its agent layer is meant to improve.

## 3. Use cases by function

Practical AI use cases across finance, procurement, operations, sales, HR and compliance.

**In Neo ERP:** one worked use case per module (for example invoice matching in finance, quote comparison in procurement, policy Q&A in HR), each with a short business case and a link to its code.

## 4. Agentic AI

The heart of the course, and the heart of the ERP.

- **Agents vs workflows vs copilots** — the same task (for example, raising a purchase order) built three ways, with a guide comparing them.
- **Design patterns** — routing, planning, tool calling, reflection and multi-agent hand-offs, each shown in a module.
- **Tool use and MCP** — core ERP operations exposed as MCP tools with clear descriptions, inputs and permissions.
- **Human-in-the-loop** — an approval queue where agents propose actions and people approve, edit or reject them.
- **Enterprise integrations** — connectors to email, files and external systems, kept behind the same tool and permission model.
- **Evaluating agents** — test sets and scoring for agent tasks, run automatically on each change.
- **Failure modes and guardrails** — examples of agents going wrong (wrong tool, bad data, prompt injection) and the guardrails that catch them.

**In Neo ERP:** the agent layer itself — the MCP tool server, approval queue, guardrails and evaluation harness.

## 5. Capabilities

The building blocks agents use.

- **Language, NLP and LLMs** — summarising records, drafting emails and quotes, classifying requests.
- **Documents and vision** — OCR and document AI to read invoices, purchase orders and shipping documents into structured data.
- **Prediction and forecasting** — demand forecasts for inventory and cash-flow forecasts for finance.
- **Search and knowledge (RAG)** — searching company policies, contracts and manuals to ground agent answers.
- **Generative media** — generating product images or short explainer content where it adds business value.

**In Neo ERP:** one working feature per capability, each placed in the module where it is most useful.

## 6. Architecture and platform

How to structure an enterprise AI system: services, agent runtime, model access, data stores and integration.

**In Neo ERP:** the [architecture](architecture.md) document, the service layout, the model gateway and the decisions behind each proposed technology choice.

## 7. Data readiness

Why AI projects fail on data, and how to get data ready: quality, ownership, master data and access.

**In Neo ERP:** a shared data model, sample datasets with deliberate quality issues, data quality checks, and a guide to preparing documents for retrieval.

## 8. Delivery and operations

Taking AI from proof of concept to production and keeping it running.

- **POC to production** — what changes between a demo and a real system.
- **MLOps and LLMOps** — prompt and model versioning, evaluation in CI, safe rollouts.
- **Monitoring** — tracking cost, latency, quality and agent behaviour over time.
- **Operating model** — who owns agents, prompts and data once they are live.

**In Neo ERP:** CI pipelines with evaluation gates, a monitoring dashboard for agent activity, and deployment guides.

## 9. Governance, risk and security

Policies, controls and security for AI in the enterprise.

**In Neo ERP:** role-based permissions for agents, the audit log, data access controls, prompt-injection defences, and a model and agent register.

## 10. Adoption and change

Helping people trust and use AI in their daily work.

**In Neo ERP:** user-facing explanations for every agent action, feedback buttons on suggestions, and guides for rolling agents out to a team step by step.

## 11. Case studies and labs

End-to-end scenarios that combine several parts of the course.

**In Neo ERP:** labs such as "procure to pay with an agent", "month-end close assistant" and "order to delivery tracking", each run against sample data in the ERP. Generic, fictional companies only.

## 12. Foundations

The underlying concepts: how machine learning and LLMs work, embeddings, prompting, evaluation basics and key terms.

**In Neo ERP:** short reference guides and small notebooks or scripts that the other lessons link back to.
