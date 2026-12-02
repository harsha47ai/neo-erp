# Platform and Command Centre

The platform is what every product shares. The Command Centre is the app that shows all products together.

## What it holds

| Record | Table | API |
| --- | --- | --- |
| Company | `platform.company` | `GET /platform/company` |
| Users | `platform.app_user` | `GET/POST /platform/users`, `PATCH /platform/users/{id}` |
| Roles and permissions | `platform.role` | `GET /platform/roles` |
| Sign-in sessions | `platform.api_token` | `POST /platform/auth/login`, `POST /platform/auth/logout`, `GET /platform/me` |
| Customers and suppliers | `platform.partner` | `GET/POST /platform/partners`, `GET/PATCH /platform/partners/{id}` |
| Audit log | `platform.audit_log` | `GET /audit-log` |
| Approval queue | `platform.approval_request` | `/approval-queue` |
| Events between products | `platform.outbox_event` | delivered by the worker |
| Document numbers | `platform.document_sequence` | `next_number()` in code |
| Products | `neo_erp/platform/products.py` | `GET /platform/products` |

## Partners

One record per company you trade with, flagged as a customer, a supplier, or both (as Odoo does with its partner table). Code, name, country, currency, tax id, payment terms and an optional credit limit. Every change is in the audit log.

## Sign-in and permissions

`NEO_ERP_AUTH_MODE` picks one of two modes:

- **`headers`** (default, for local development): callers say who they are with `X-Actor-Id` and nothing is checked. The order desk UI works this way.
- **`token`**: callers sign in with `POST /platform/auth/login` and send `Authorization: Bearer <token>`. Tokens last `NEO_ERP_TOKEN_TTL_HOURS` (12 by default) and are revoked on logout, password change or deactivation. Only a hash of each token is stored; passwords are hashed with scrypt.

A permission looks like `<product>.<record>:<action>`, for example `procurement.purchase_order:approve`. Roles hold patterns: `*` (everything), `finance.*` (all of finance), `*:read` (read anything). Managing users needs `platform.user:manage`, which only `admin` has.

| Role | Can |
| --- | --- |
| `admin` | Everything |
| `viewer` | Read anything |
| `buyer` | Partners, suppliers, purchase orders (not approve) |
| `approver` | Approve purchase orders and other approvals |
| `sales` | Partners, sales and CRM |
| `accountant` | Finance |
| `warehouse` | Inventory |
| `hr_manager` | HR |

Permission checks are on the platform routes now. Each product adds them to its own routes on its build day.

## Sample data

`python -m neo_erp.platform.seed` (run by the `migrate` service in Docker) adds the demo company, the roles above, six demo users (`admin@neo.example`, `buyer@neo.example`, `approver@neo.example`, `sales@neo.example`, `accounts@neo.example`, `viewer@neo.example`) and four partners. Demo users share the password in `NEO_ERP_DEMO_PASSWORD` (default `neo-demo-123`). Change it before anyone else can reach the app.

## Command Centre screens

- **All products**: every product, whether it is available yet, its schema and what it builds on.
- **Customers and suppliers**, **Users and roles**, **Audit log**: shared records.
- The order desk, approvals and agent pages carry on as before.
