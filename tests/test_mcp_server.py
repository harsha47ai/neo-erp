"""The MCP server: same tools and guards as the order desk agent, driven by an MCP client."""

import json
import os
import subprocess
import sys
from pathlib import Path

import anyio
from mcp import Client, StdioServerParameters
from sqlmodel import Session, select

from neo_erp.agent import scope
from neo_erp.mcp_server import NeoErpMcp, build_server
from neo_erp.models import AgentRun, AgentStep, Approval, ApprovalStatus, OrderStatus, RunStatus, SalesOrder

ACME_LINES = [{"sku": "SKU-1001", "quantity": 30}, {"sku": "SKU-2002", "quantity": 10}]
WRITE_TOOLS = {"draft_sales_order", "propose_reorder"}


def call(app: NeoErpMcp, *calls: tuple[str, dict]) -> list:
    """Connect an in-process MCP client, make the calls, disconnect, and return the results."""

    async def go():
        async with Client(build_server(app)) as client:
            return [await client.call_tool(name, args) for name, args in calls]

    return anyio.run(go)


def list_tools(app: NeoErpMcp) -> list:
    async def go():
        async with Client(build_server(app)) as client:
            return (await client.list_tools()).tools

    return anyio.run(go)


def body(result) -> dict:
    return json.loads(result.content[0].text)


def test_lists_the_order_desk_tools_with_their_definitions(engine):
    tools = {t.name: t for t in list_tools(NeoErpMcp(lambda: Session(engine)))}
    assert set(tools) == {"find_customer", "search_products", "get_stock", "check_availability",
                          "sales_velocity", "draft_sales_order", "propose_reorder"}
    # Same schema the built-in agent's model sees.
    from neo_erp.agent.tools import TOOLS

    assert tools["draft_sales_order"].input_schema == TOOLS["draft_sales_order"].json_schema()
    assert tools["get_stock"].annotations.read_only_hint is True
    assert tools["draft_sales_order"].annotations.read_only_hint is False
    assert tools["draft_sales_order"].annotations.destructive_hint is False


def test_no_tool_can_confirm_place_or_approve(engine):
    names = {t.name for t in list_tools(NeoErpMcp(lambda: Session(engine)))}
    assert not any(word in name for name in names for word in ("confirm", "place", "approve", "decide", "delete"))
    assert not (scope.MCP_CLIENT.permissions & {"sales_order:confirm", "reorder:place", "approval:decide"})


def test_draft_waits_for_a_person_and_is_recorded_as_a_run(engine):
    app = NeoErpMcp(lambda: Session(engine), requested_by="dana")
    found, drafted = call(app, ("find_customer", {"query": "acme"}),
                          ("draft_sales_order", {"customer_code": "ACME", "lines": ACME_LINES}))
    assert not found.is_error and body(found)["customers"][0]["code"] == "ACME"
    assert not drafted.is_error
    out = body(drafted)
    assert drafted.structured_content == out

    with Session(engine) as s:
        approval = s.get(Approval, out["approval_id"])
        assert approval.status == ApprovalStatus.pending
        assert approval.requested_by == "agent:mcp"
        assert approval.run_id == app.run_id
        order = s.exec(select(SalesOrder).where(SalesOrder.id == approval.record_id)).one()
        assert order.status == OrderStatus.draft  # not confirmed

        run = s.get(AgentRun, app.run_id)
        assert (run.agent_name, run.provider, run.requested_by) == ("mcp", "mcp", "dana")
        assert run.tool_calls == 2
        assert run.status == RunStatus.completed  # closed when the client disconnected
        steps = s.exec(select(AgentStep).where(AgentStep.run_id == run.id).order_by(AgentStep.seq)).all()
        assert [(st.name, st.status) for st in steps] == [("find_customer", "ok"), ("draft_sales_order", "ok")]


def test_same_draft_twice_in_a_session_is_made_once(engine):
    app = NeoErpMcp(lambda: Session(engine))
    args = {"customer_code": "ACME", "lines": ACME_LINES}
    first, second = call(app, ("draft_sales_order", args), ("draft_sales_order", args))
    assert body(first)["approval_id"] == body(second)["approval_id"]
    assert body(second)["duplicate"] is True


def test_read_only_hides_and_refuses_write_tools(engine):
    app = NeoErpMcp(lambda: Session(engine), read_only=True)
    assert not WRITE_TOOLS & {t.name for t in list_tools(app)}
    (result,) = call(app, ("propose_reorder", {"sku": "SKU-1001", "quantity": 10, "reason": "running low"}))
    assert result.is_error and body(result)["error"] == "permission_denied"
    with Session(engine) as s:
        assert s.exec(select(Approval)).all() == []


def test_customer_binding_blocks_drafts_for_other_customers(engine):
    app = NeoErpMcp(lambda: Session(engine), customer_code="bluejay")
    (result,) = call(app, ("draft_sales_order", {"customer_code": "ACME", "lines": ACME_LINES}))
    assert result.is_error and "BLUEJAY" in body(result)["message"]


def test_bad_input_and_business_errors_come_back_readable(engine):
    app = NeoErpMcp(lambda: Session(engine))
    bad, unknown, short = call(
        app,
        ("get_stock", {"sku": "x"}),
        ("confirm_sales_order", {"order_id": 1}),
        ("draft_sales_order", {"customer_code": "ACME", "lines": [{"sku": "SKU-1001", "quantity": 99_999}]}),
    )
    assert bad.is_error and body(bad)["error"] == "invalid_input"
    assert unknown.is_error and body(unknown)["error"] == "unknown_tool"
    assert short.is_error and "short_lines" in json.dumps(body(short))


def test_tool_call_limit_per_session(engine):
    app = NeoErpMcp(lambda: Session(engine), max_tool_calls=1)
    first, second = call(app, ("get_stock", {"sku": "SKU-1001"}), ("get_stock", {"sku": "SKU-1001"}))
    assert not first.is_error
    assert second.is_error and body(second)["error"] == "limit_reached"


def test_listing_tools_writes_nothing(engine):
    list_tools(NeoErpMcp(lambda: Session(engine)))
    with Session(engine) as s:
        assert s.exec(select(AgentRun)).all() == []


def test_runs_over_stdio_as_a_real_process(tmp_path: Path):
    """What Claude Desktop or Claude Code does: start the server as a process and talk over stdin/stdout."""
    db_url = f"sqlite:///{tmp_path / 'neo_erp.db'}"
    env = os.environ | {"NEO_ERP_DATABASE_URL": db_url, "NEO_ERP_MCP_READ_ONLY": "true"}
    repo = Path(__file__).resolve().parents[1]
    subprocess.run([sys.executable, "-m", "neo_erp.seed"], cwd=repo, env=env, check=True, capture_output=True)
    params = StdioServerParameters(command=sys.executable, args=["-m", "neo_erp.mcp_server"], env=env, cwd=str(repo))

    async def go():
        async with Client(params) as client:
            tools = (await client.list_tools()).tools
            result = await client.call_tool("search_products", {"query": "SKU-1001"})
            return tools, result

    tools, result = anyio.run(go)
    assert {t.name for t in tools} == {"find_customer", "search_products", "get_stock", "check_availability",
                                       "sales_velocity"}
    assert body(result)["products"][0]["sku"] == "SKU-1001"
