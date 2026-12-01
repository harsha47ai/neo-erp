# Modules

Neo ERP is a generic ERP. Each module has two parts:

- **Core service** — data, business rules and APIs. The system of record.
- **Agent layer** — tools (exposed through MCP) and agents that use them, with human approval for high-impact actions.

Modules are built as packages inside the [core service](../core/README.md) (one service with clear module boundaries, as [the architecture](../docs/architecture.md) suggests). Procurement is the first; the rest are placeholders.

| Module | Folder (planned) | Core service scope | Agent layer ideas | Status |
| --- | --- | --- | --- | --- |
| Finance and accounting | `finance/` | Chart of accounts, ledger, invoices, payments, period close | Invoice matching, anomaly flags, close checklist assistant | Planned |
| Procurement | `core/neo_erp/procurement/` | Suppliers, requisitions, quotes, purchase orders | Quote comparison, PO drafts for approval, supplier Q&A | Core service started: suppliers and purchase orders |
| Inventory | `inventory/` | Items, warehouses, stock levels, movements | Reorder suggestions, demand forecasts, discrepancy checks | Planned |
| Sales and CRM | `sales/` | Customers, leads, quotes, sales orders | Lead summaries, quote drafting, follow-up suggestions | Planned |
| Supply chain and trade | `supply-chain/` | Shipments, carriers, trade documents | Shipment tracking, document checks, delay alerts | Planned |
| HR | `hr/` | Employees, leave, onboarding | Policy Q&A, onboarding checklists, leave triage | Planned |
| Compliance | `compliance/` | Policies, controls, audit evidence | Control checks, evidence gathering, policy lookups | Planned |

See the [architecture](../docs/architecture.md) for how modules and agents fit together.
