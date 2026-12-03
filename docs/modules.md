# Products

Neo ERP is a generic ERP made of products. Each product has two parts:

- **Core service.** Data, business rules and APIs: the system of record. Its tables live in the product's own PostgreSQL schema.
- **Agent layer.** Tools (also served over MCP) and agents that use them, with human approval for high-impact actions.

The registry in [`neo_erp/platform/products.py`](../neo_erp/platform/products.py) is the source of truth; `GET /platform/products` returns it. Products are listed in build order, and each only depends on products above it.

| Product | Package | Schema | Core scope | Agent ideas | Status |
| --- | --- | --- | --- | --- | --- |
| Platform and Command Centre | `neo_erp/platform/` | `platform` | Users, roles, sign-in, partners, audit log, approval queue, numbering, events, product registry | Agent desk across products | Available ([docs](products/platform/README.md)) |
| Inventory | `neo_erp/inventory/` | `inventory` | Items, warehouses, stock moves, reservations, reorder rules | Reorder suggestions, discrepancy checks | Planned (first version inside the order desk) |
| Sales | `neo_erp/sales/` | `sales` | Customers, quotations, sales orders, deliveries | Order desk agent, quote drafting | Available (order desk) |
| Procurement | `neo_erp/procurement/` | `procurement` | Suppliers, purchase orders, approvals | PO drafts for approval, quote comparison | Available |
| Finance and Accounting | `neo_erp/finance/` | `finance` | Chart of accounts, journals, invoices, payments, reports | Invoice matching, anomaly flags | Planned |
| CRM | `neo_erp/crm/` | `crm` | Leads, opportunities, pipeline, activities | Lead summaries, follow-up drafts | Planned |
| HR | `neo_erp/hr/` | `hr` | Employees, departments, leave, attendance, expense claims | Policy Q&A, leave triage | Planned |
| Manufacturing | `neo_erp/manufacturing/` | `manufacturing` | Bills of materials, work centres, work orders | Material shortage alerts | Planned |

Shipments are part of Inventory, and compliance controls are part of the platform.

See the [architecture](architecture.md) and the [decision records](adr/README.md) for how products fit together.
