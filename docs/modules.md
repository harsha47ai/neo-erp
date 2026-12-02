# Modules

Neo ERP is a generic ERP. Each module has two parts:

- **Core service** — data, business rules and APIs. The system of record.
- **Agent layer** — tools (exposed through MCP) and agents that use them, with human approval for high-impact actions.

Most modules below are still planned. Sales and inventory have a first working version in [`neo_erp/services/`](../neo_erp/services/). As more modules land, each gets its own subpackage, for example `neo_erp/procurement/`.

| Module | Package (planned) | Core service scope | Agent layer ideas | Status |
| --- | --- | --- | --- | --- |
| Finance and accounting | `neo_erp/finance/` | Chart of accounts, ledger, invoices, payments, period close | Invoice matching, anomaly flags, close checklist assistant | Planned |
| Procurement | `neo_erp/procurement/` | Suppliers, requisitions, quotes, purchase orders | Quote comparison, PO drafts for approval, supplier Q&A | Planned |
| Inventory | `neo_erp/inventory/` | Items, warehouses, stock levels, movements | Reorder suggestions, demand forecasts, discrepancy checks | In progress |
| Sales and CRM | `neo_erp/sales/` | Customers, leads, quotes, sales orders | Lead summaries, quote drafting, follow-up suggestions | In progress |
| Supply chain and trade | `neo_erp/supply_chain/` | Shipments, carriers, trade documents | Shipment tracking, document checks, delay alerts | Planned |
| HR | `neo_erp/hr/` | Employees, leave, onboarding | Policy Q&A, onboarding checklists, leave triage | Planned |
| Compliance | `neo_erp/compliance/` | Policies, controls, audit evidence | Control checks, evidence gathering, policy lookups | Planned |

See the [architecture](../docs/architecture.md) for how modules and agents fit together.
