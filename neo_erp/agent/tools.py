"""Agent tools: thin, typed wrappers over the service layer.

Each tool declares:
- a Pydantic input model (validated before the tool runs; extra fields rejected),
- the permission it needs (see scope.py),
- whether it writes (write tools get an idempotency key from the runner).

No tool runs SQL, and no tool can confirm an order or place a reorder.
"""

import hashlib
import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlmodel import Session

from neo_erp.agent import scope as perms
from neo_erp.agent.outputs import AgentReport
from neo_erp.services import inventory, sales, workflows
from neo_erp.services.errors import BusinessError, InvalidRequest, NotAllowed, NotFound

log = logging.getLogger("neo_erp.agent")


@dataclass(frozen=True)
class ToolContext:
    session: Session
    run_id: str
    actor: str  # the agent identity, e.g. "agent:order-desk"
    run_scope: perms.RunScope
    idempotency_key: str | None = None  # set by the runner for write tools


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


SKU = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9-]+$")


class OrderLine(ToolInput):
    sku: str = SKU
    quantity: int = Field(gt=0, le=100_000)


# --- Inputs ----------------------------------------------------------------


class FindCustomerInput(ToolInput):
    query: str = Field(min_length=1, max_length=100, description="Part of the customer name or code.")


class SearchProductsInput(ToolInput):
    query: str = Field(min_length=1, max_length=100, description="Part of the SKU or product name.")


class GetStockInput(ToolInput):
    sku: str = SKU


class CheckAvailabilityInput(ToolInput):
    lines: list[OrderLine] = Field(min_length=1, max_length=20)


class SalesVelocityInput(ToolInput):
    horizon_days: int = Field(default=14, ge=1, le=180, description="How far ahead to look for stock-outs.")
    lookback_days: int = Field(default=30, ge=7, le=365, description="Sales history window used for the pace.")
    skus: list[str] | None = Field(default=None, max_length=50, description="Limit to these SKUs; all if omitted.")


class DraftSalesOrderInput(ToolInput):
    customer_code: str = Field(min_length=1, max_length=40)
    lines: list[OrderLine] = Field(min_length=1, max_length=20)
    requested_date: date | None = Field(default=None, description="Date the customer wants delivery, YYYY-MM-DD.")
    customer_note: str | None = Field(default=None, max_length=500, description="The customer's own words, if any.")


class ProposeReorderInput(ToolInput):
    sku: str = SKU
    quantity: int = Field(gt=0, le=100_000)
    reason: str = Field(min_length=3, max_length=300)


# --- Procurement inputs (PostgreSQL only; see docs/procurement.md) ------------

# The most an agent may put on one purchase order, in the order's currency.
# Anything larger has to be raised by a person.
AGENT_PO_LIMIT = Decimal("25000")


class SearchSuppliersInput(ToolInput):
    query: str = Field(default="", max_length=100, description="Part of the supplier name or code. Empty lists all.")
    include_inactive: bool = Field(default=False, description="Inactive suppliers cannot receive orders.")


class GetSupplierInput(ToolInput):
    supplier_id: int = Field(gt=0)


class ListPurchaseOrdersInput(ToolInput):
    status: str | None = Field(default=None, pattern=r"^(draft|pending_approval|approved|rejected|cancelled)$")
    supplier_id: int | None = Field(default=None, gt=0)
    limit: int = Field(default=10, ge=1, le=20)


class PurchaseOrderLine(ToolInput):
    description: str = Field(min_length=1, max_length=500, description="What is being bought.")
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    unit_price: Decimal = Field(ge=0, max_digits=14, decimal_places=2, description="Per unit, before tax.")
    item_code: str | None = Field(default=None, max_length=64)


class DraftPurchaseOrderInput(ToolInput):
    supplier_id: int = Field(gt=0)
    lines: list[PurchaseOrderLine] = Field(min_length=1, max_length=50)
    expected_delivery_date: date | None = Field(default=None, description="YYYY-MM-DD.")
    notes: str = Field(min_length=3, max_length=1000, description="The business reason for the order.")


# --- Handlers ----------------------------------------------------------------


def _find_customer(ctx: ToolContext, args: FindCustomerInput) -> dict:
    found = sales.find_customers(ctx.session, args.query)
    return {"customers": [{"code": c.code, "name": c.name} for c in found]}


def _search_products(ctx: ToolContext, args: SearchProductsInput) -> dict:
    found = inventory.search_products(ctx.session, args.query)
    return {
        "products": [
            {"sku": p.sku, "name": p.name, "unit_price_cents": p.unit_price_cents, "on_hand": p.on_hand} for p in found
        ]
    }


def _get_stock(ctx: ToolContext, args: GetStockInput) -> dict:
    return asdict(inventory.stock_level(ctx.session, args.sku))


def _check_availability(ctx: ToolContext, args: CheckAvailabilityInput) -> dict:
    lines = [(line.sku, line.quantity) for line in args.lines]
    return inventory.check_availability(ctx.session, lines).to_dict()


def _sales_velocity(ctx: ToolContext, args: SalesVelocityInput) -> dict:
    rows = inventory.sales_velocity(
        ctx.session, lookback_days=args.lookback_days, horizon_days=args.horizon_days, skus=args.skus
    )
    return {"horizon_days": args.horizon_days, "lookback_days": args.lookback_days, "products": [asdict(r) for r in rows]}


def _draft_sales_order(ctx: ToolContext, args: DraftSalesOrderInput) -> dict:
    bound = ctx.run_scope.customer_code
    if bound and args.customer_code.upper() != bound:
        raise NotAllowed(f"This run may only draft orders for customer {bound}.")
    return workflows.draft_order_for_approval(
        ctx.session,
        customer_code=args.customer_code,
        lines=[(line.sku, line.quantity) for line in args.lines],
        requested_date=args.requested_date,
        customer_note=args.customer_note,
        created_by=ctx.actor,
        idempotency_key=ctx.idempotency_key,
        run_id=ctx.run_id,
    ) | {"next_step": "A person must approve this draft before the order is confirmed."}


def _propose_reorder(ctx: ToolContext, args: ProposeReorderInput) -> dict:
    return workflows.propose_reorder_for_approval(
        ctx.session,
        sku=args.sku,
        quantity=args.quantity,
        reason=args.reason,
        created_by=ctx.actor,
        idempotency_key=ctx.idempotency_key,
        run_id=ctx.run_id,
    ) | {"next_step": "A person must approve this proposal before the reorder is placed."}


# --- Procurement handlers ------------------------------------------------------
#
# Procurement's service raises its own DomainError types; they are turned into the
# BusinessError types above so the runner and the MCP server report them the same way.


def _procurement_error(exc: Exception) -> BusinessError:
    from neo_erp.common import errors as perr

    if isinstance(exc, perr.NotFound):
        return NotFound(str(exc))
    if isinstance(exc, perr.Forbidden):
        return NotAllowed(str(exc))
    return InvalidRequest(str(exc))


def _supplier_view(supplier) -> dict:
    return {
        "id": supplier.id, "code": supplier.code, "name": supplier.name, "country": supplier.country,
        "currency": supplier.currency, "payment_terms_days": supplier.payment_terms_days,
        "is_active": supplier.is_active,
    }


def _po_view(po) -> dict:
    from neo_erp.procurement.schemas import PurchaseOrderRead

    data = PurchaseOrderRead.model_validate(po).model_dump(mode="json", exclude={"updated_at"})
    for line in data.get("lines", []):
        line.pop("id", None)
    return data


def _search_suppliers(ctx: ToolContext, args: SearchSuppliersInput) -> dict:
    from neo_erp.procurement import service

    found = service.list_suppliers(ctx.session, active_only=not args.include_inactive, search=args.query or None,
                                   limit=20)
    return {"suppliers": [_supplier_view(s) for s in found]}


def _get_supplier(ctx: ToolContext, args: GetSupplierInput) -> dict:
    from neo_erp.procurement import service

    supplier = service.get_supplier(ctx.session, args.supplier_id)
    if supplier is None:
        raise NotFound(f"No supplier with id {args.supplier_id}. Use search_suppliers to find it.")
    return _supplier_view(supplier)


def _list_purchase_orders(ctx: ToolContext, args: ListPurchaseOrdersInput) -> dict:
    from neo_erp.procurement import service
    from neo_erp.procurement.models import PurchaseOrderStatus

    orders = service.list_purchase_orders(
        ctx.session, status=PurchaseOrderStatus(args.status) if args.status else None,
        supplier_id=args.supplier_id, limit=args.limit,
    )
    return {"purchase_orders": [_po_view(po) for po in orders]}


def _draft_purchase_order(ctx: ToolContext, args: DraftPurchaseOrderInput) -> dict:
    from neo_erp.approvals import queue
    from neo_erp.common.actor import Actor, ActorType
    from neo_erp.common.errors import DomainError
    from neo_erp.models import AgentStep
    from neo_erp.procurement import service
    from neo_erp.procurement.schemas import PurchaseOrderCreate
    from sqlmodel import select

    total = sum((line.quantity * line.unit_price for line in args.lines), Decimal("0"))
    if total > AGENT_PO_LIMIT:
        raise NotAllowed(f"Order total {total:,.2f} is over the agent limit of {AGENT_PO_LIMIT:,}. "
                         "A person must raise this order.")

    # Idempotency: the same draft with the same input in the same run is made once.
    # Procurement has no idempotency key of its own, so look in this run's trail.
    earlier = ctx.session.exec(select(AgentStep).where(
        AgentStep.run_id == ctx.run_id, AgentStep.name == "draft_purchase_order", AgentStep.status == "ok")).all()
    for step in earlier:
        try:
            same = DraftPurchaseOrderInput.model_validate(step.input or {}) == args
        except ValueError:
            same = False
        if same and step.output:
            return step.output | {"duplicate": True}

    data = PurchaseOrderCreate(
        supplier_id=args.supplier_id,
        expected_delivery_date=args.expected_delivery_date,
        notes=args.notes,
        lines=[line.model_dump() for line in args.lines],
    )
    try:
        # An agent's order goes straight to pending_approval and into the approval queue.
        po = service.create_purchase_order_draft(ctx.session, data, Actor(id=ctx.actor, type=ActorType.AGENT))
        request = queue.find_pending(ctx.session, service.ENTITY, po.id)
    except DomainError as exc:
        raise _procurement_error(exc) from exc
    ctx.session.commit()  # the order, its audit entries and its approval request land together
    return {
        "purchase_order": _po_view(po),
        "approval_request_id": request.id if request else None,
        "duplicate": False,
        "next_step": "A person must approve this purchase order before it is sent to the supplier.",
    }


# --- Registry ----------------------------------------------------------------


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_model: type[BaseModel]
    permission: str
    writes: bool
    handler: Callable[[ToolContext, BaseModel], dict] | None
    # What the tool calls under the hood, shown on the Agents screen.
    service: str = ""
    http: str | None = None  # the matching HTTP endpoint for people, if there is one

    def json_schema(self) -> dict:
        # Inline nested models so the schema works with providers that do not resolve $ref.
        return _inline_refs(self.input_model.model_json_schema())


def _inline_refs(schema: dict) -> dict:
    defs = schema.pop("$defs", {})

    def resolve(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return resolve(dict(defs[node["$ref"].split("/")[-1]]))
            return {k: resolve(v) for k, v in node.items()}
        if isinstance(node, list):
            return [resolve(v) for v in node]
        return node

    return resolve(schema)


SUBMIT_REPORT = "submit_report"

TOOLS: dict[str, Tool] = {
    t.name: t
    for t in [
        Tool("find_customer", "Find customers by part of their name or code.", FindCustomerInput,
             perms.CUSTOMER_READ, False, _find_customer,
             "services.sales.find_customers", "GET /customers"),
        Tool("search_products", "Search products by part of the SKU or name.", SearchProductsInput,
             perms.PRODUCT_READ, False, _search_products,
             "services.inventory.search_products", "GET /products"),
        Tool("get_stock", "Get stock on hand, units in open drafts and reorder settings for one SKU.",
             GetStockInput, perms.STOCK_READ, False, _get_stock,
             "services.inventory.stock_level", "GET /products/{sku}/stock"),
        Tool("check_availability", "Check whether requested quantities can ship from stock on hand now. "
             "Returns shortfalls and the earliest restock date for short lines.", CheckAvailabilityInput,
             perms.STOCK_READ, False, _check_availability,
             "services.inventory.check_availability"),
        Tool("sales_velocity", "Average daily sales per product, days of stock cover, whether it runs out "
             "within the horizon, and a suggested reorder quantity.", SalesVelocityInput,
             perms.SALES_READ, False, _sales_velocity,
             "services.inventory.sales_velocity"),
        Tool("draft_sales_order", "Create a DRAFT sales order and request human approval to confirm it. "
             "Fails if any line cannot ship from stock. Does not confirm the order.", DraftSalesOrderInput,
             perms.SALES_ORDER_DRAFT, True, _draft_sales_order,
             "services.workflows.draft_order_for_approval"),
        Tool("propose_reorder", "Create a reorder PROPOSAL and request human approval to place it. "
             "Does not place the reorder.", ProposeReorderInput,
             perms.REORDER_PROPOSE, True, _propose_reorder,
             "services.workflows.propose_reorder_for_approval"),
        # Procurement. Only offered when the database is PostgreSQL (see procurement_available).
        Tool("search_suppliers", "Find suppliers whose name or code contains the query. Inactive suppliers "
             "are hidden unless include_inactive is true; they cannot receive orders.", SearchSuppliersInput,
             perms.SUPPLIER_READ, False, _search_suppliers,
             "procurement.service.list_suppliers", "GET /procurement/suppliers"),
        Tool("get_supplier", "Get one supplier by id: code, name, country, currency, payment terms and "
             "whether it is active.", GetSupplierInput, perms.SUPPLIER_READ, False, _get_supplier,
             "procurement.service.get_supplier", "GET /procurement/suppliers/{supplier_id}"),
        Tool("list_purchase_orders", "List recent purchase orders, newest first, optionally by status or "
             "supplier.", ListPurchaseOrdersInput, perms.PURCHASE_ORDER_READ, False, _list_purchase_orders,
             "procurement.service.list_purchase_orders", "GET /procurement/purchase-orders"),
        Tool("draft_purchase_order", "Create a purchase order for an active supplier. It is saved as "
             "pending_approval and put in the approval queue; it is not sent and commits no spend until a "
             "person approves it. Prices are in the supplier's currency. Orders over 25,000 are refused: a "
             "person must raise those. Put the business reason in notes.", DraftPurchaseOrderInput,
             perms.PURCHASE_ORDER_DRAFT, True, _draft_purchase_order,
             "procurement.service.create_purchase_order_draft"),
        # The final answer. Handled by the runner, always allowed.
        Tool(SUBMIT_REPORT, "Finish the run with your structured answer. Call exactly once, last.",
             AgentReport, "report:submit", False, None, "the runner itself (ends the run)"),
    ]
}


PROCUREMENT_TOOLS = frozenset({"search_suppliers", "get_supplier", "list_purchase_orders", "draft_purchase_order"})


def procurement_available(session: Session) -> bool:
    """Procurement tables only exist in PostgreSQL (created by the Alembic migrations)."""
    return session.get_bind().dialect.name == "postgresql"


def visible_tools(run_scope: perms.RunScope) -> list[Tool]:
    """Least privilege: the model only sees the tools this run is allowed to use."""
    return [t for t in TOOLS.values() if t.name == SUBMIT_REPORT or run_scope.allows(t.permission)]


def access_level(tool: Tool) -> str:
    """How much a tool can change, in words a person reads on the Agents screen."""
    if tool.name == SUBMIT_REPORT:
        return "finish"
    return "draft_needs_approval" if tool.writes else "read_only"


def tool_definition(tool: Tool) -> dict:
    """The tool exactly as the model sees it, plus what it may do and what it calls."""
    return {
        "name": tool.name,
        "description": tool.description,
        "input_schema": tool.json_schema(),
        "permission": tool.permission,
        "access": access_level(tool),
        "needs_human_approval": tool.writes,
        "service": tool.service,
        "http": tool.http,
    }


def execute_tool(
    session: Session, *, run_id: str, actor: str, run_scope: perms.RunScope, name: str, arguments: dict | None
) -> tuple[dict, str]:
    """Run one tool call with every guard, and return (output, status).

    status is "ok", "error" or "denied". Never raises: failures come back as an
    output the caller (a model, or an MCP client) can read and act on. Used by the
    agent runner and by the MCP server, so both apply exactly the same rules.
    """
    tool = TOOLS.get(name)

    # 1. Permission check, in code. The visible tool list is a convenience; this is the guard.
    if tool is None or tool.handler is None:
        return {"error": "unknown_tool", "message": f"There is no tool named {name}."}, "denied"
    if not run_scope.allows(tool.permission):
        return {"error": "permission_denied", "message": f"This run is not allowed to use {name}."}, "denied"

    # 2. Input validation.
    try:
        args = tool.input_model.model_validate(arguments or {})
    except ValidationError as exc:
        errors = [{"field": ".".join(map(str, e["loc"])), "problem": e["msg"]} for e in exc.errors()]
        return {"error": "invalid_input", "details": errors}, "error"

    # 3. Idempotency: the same write with the same input in the same run is done once.
    key = None
    if tool.writes:
        key = hashlib.sha256(f"{run_id}|{tool.name}|{args.model_dump_json()}".encode()).hexdigest()[:32]

    # 4. Execute through the service layer; business errors go back to the caller.
    ctx = ToolContext(session, run_id, actor, run_scope, key)
    try:
        return tool.handler(ctx, args), "ok"
    except BusinessError as exc:
        session.rollback()
        return exc.to_dict(), "error"
    except Exception:
        session.rollback()
        log.exception("tool_crashed", extra={"run_id": run_id, "tool": name})
        return {"error": "internal_error", "message": "The tool failed unexpectedly."}, "error"
