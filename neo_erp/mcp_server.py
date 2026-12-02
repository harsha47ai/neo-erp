"""Neo ERP as an MCP server, so Claude Desktop, Claude Code or any MCP client can use it.

Run it over stdio (the client starts it for you, see the README):

    python -m neo_erp.mcp_server

It serves the order desk agent's tools, with the same definitions, the same
permissions and the same guards (permission check, input validation,
idempotency, service layer only). Nothing here is new business logic: every
call goes through `tools.execute_tool`, exactly like a run of the built-in agent.

What an MCP client can and cannot do:

- Read: customers, products, stock, availability, sales velocity and, on
  PostgreSQL, suppliers and purchase orders.
- Write: only a DRAFT sales order, a reorder PROPOSAL or a purchase order in
  pending_approval, each waiting for a person. A person approves or rejects it
  in Neo ERP. No tool confirms an order, places a reorder, approves a purchase
  order or decides an approval, because no agent profile holds those permissions.
- NEO_ERP_MCP_READ_ONLY=true removes the write tools entirely.
- NEO_ERP_MCP_CUSTOMER_CODE=C001 only allows drafts for that customer.

Each MCP session is recorded as one agent run (agent "mcp"), with every tool
call as a step, so it shows up under Agent runs next to the built-in agent's.
"""

from __future__ import annotations

import json
import logging
import sys
import threading
import time
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

import anyio
import mcp_types as types
from mcp.server.lowlevel import Server
from sqlmodel import Session

from neo_erp.agent import tools as toolbox
from neo_erp.agent.scope import MCP_CLIENT, PROCUREMENT_PERMISSIONS, RunScope
from neo_erp.config import Settings, get_settings
from neo_erp.models import AgentRun, AgentStep, RunStatus, StepKind, utcnow

log = logging.getLogger("neo_erp.mcp")

SERVER_NAME = "neo-erp"
INSTRUCTIONS = (
    "Neo ERP sales, inventory and procurement tools. Look customers, products and suppliers up before "
    "drafting. draft_sales_order, propose_reorder and draft_purchase_order only create drafts that wait "
    "for a person to approve them in Neo ERP; tell the user that, and give them the approval id. Nothing "
    "here confirms an order, places a reorder or approves a purchase order."
)


def mcp_run_scope(session_factory: Callable[[], Session], *, read_only: bool, customer_code: str | None) -> RunScope:
    """The MCP profile's permissions, narrowed by settings, without procurement on a database that lacks it."""
    run_scope = RunScope.for_run(MCP_CLIENT, read_only=read_only, customer_code=customer_code)
    with session_factory() as session:
        if toolbox.procurement_available(session):
            return run_scope
    return RunScope(run_scope.permissions - PROCUREMENT_PERMISSIONS, run_scope.customer_code)


def _annotations(tool: toolbox.Tool) -> types.ToolAnnotations:
    title = tool.name.replace("_", " ").capitalize()
    if not tool.writes:
        return types.ToolAnnotations(title=title, read_only_hint=True, open_world_hint=False)
    # Writes only add a draft plus a pending approval; repeating the same call in a
    # session returns the same draft (idempotency key), so it is safe to retry.
    return types.ToolAnnotations(
        title=title, read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False
    )


class NeoErpMcp:
    """Tool listing and tool calls for one MCP session, recorded as one agent run."""

    def __init__(
        self,
        session_factory: Callable[[], Session],
        *,
        read_only: bool = False,
        customer_code: str | None = None,
        requested_by: str = "mcp-user",
        max_tool_calls: int = 200,
    ):
        self.session_factory = session_factory
        self.run_scope = mcp_run_scope(session_factory, read_only=read_only, customer_code=customer_code)
        self.requested_by = requested_by
        self.max_tool_calls = max_tool_calls
        self.run_id: str | None = None
        self._seq = 0
        self._lock = threading.Lock()  # one tool call at a time keeps the run's counters right

    @classmethod
    def from_settings(cls, settings: Settings, session_factory: Callable[[], Session]) -> NeoErpMcp:
        return cls(
            session_factory,
            read_only=settings.mcp_read_only,
            customer_code=settings.mcp_customer_code,
            requested_by=settings.mcp_requested_by,
            max_tool_calls=settings.mcp_max_tool_calls,
        )

    # ------------------------------------------------------------------ tools

    def visible_tools(self) -> list[toolbox.Tool]:
        """Least privilege: the client only sees the tools this session may use."""
        return [t for t in toolbox.visible_tools(self.run_scope) if t.name != toolbox.SUBMIT_REPORT]

    def list_tools(self) -> list[types.Tool]:
        return [
            types.Tool(
                name=t.name,
                description=t.description,
                input_schema=t.json_schema(),
                annotations=_annotations(t),
            )
            for t in self.visible_tools()
        ]

    def call_tool(self, name: str, arguments: dict[str, Any] | None) -> tuple[dict, bool]:
        """Run one tool call. Returns (output, is_error). Never raises."""
        with self._lock, self.session_factory() as session:
            run = self._run(session)
            if run.tool_calls >= self.max_tool_calls:
                output = {
                    "error": "limit_reached",
                    "message": f"This session has used its {self.max_tool_calls} tool calls. Start a new session.",
                }
                self._record(session, run, name, arguments, output, "denied", 0)
                return output, True

            run.tool_calls += 1
            session.add(run)
            session.commit()  # count the call even if the tool fails and rolls back

            started = time.perf_counter()
            output, status = toolbox.execute_tool(
                session,
                run_id=run.id,
                actor=MCP_CLIENT.identity,
                run_scope=self.run_scope,
                name=name,
                arguments=arguments,
            )
            if status == "ok" and "next_step" in output:
                where = "Approval queue" if name == "draft_purchase_order" else "Approvals"
                output = output | {"approve_in": f"Neo ERP, {where}"}
            self._record(session, run, name, arguments, output, status, int((time.perf_counter() - started) * 1000))
            log.info("mcp_tool_call", extra={"run_id": run.id, "tool": name, "status": status})
            return output, status != "ok"

    def close(self) -> None:
        """Mark the session's run as finished. Called when the client disconnects."""
        if self.run_id is None:
            return
        with self.session_factory() as session:
            run = session.get(AgentRun, self.run_id)
            if run and run.status == RunStatus.running:
                run.status = RunStatus.completed
                run.ended_at = utcnow()
                session.add(run)
                session.commit()

    # ------------------------------------------------------------------ audit

    def _run(self, session: Session) -> AgentRun:
        """The agent run for this session, created on the first tool call (listing tools writes nothing)."""
        if self.run_id is not None:
            return session.get(AgentRun, self.run_id)
        scope = sorted(self.run_scope.permissions)
        if self.run_scope.customer_code:
            scope.append(f"customer:{self.run_scope.customer_code}")
        run = AgentRun(
            id=str(uuid.uuid4()),
            agent_name=MCP_CLIENT.name,
            request="MCP session: tool calls from an outside MCP client.",
            requested_by=self.requested_by,
            provider="mcp",
            model="MCP client's own model",
            scope=scope,
            limits={"max_tool_calls": self.max_tool_calls},
        )
        session.add(run)
        session.commit()
        self.run_id = run.id
        log.info("mcp_session_started", extra={"run_id": run.id, "requested_by": self.requested_by})
        return run

    def _record(self, session: Session, run: AgentRun, name: str, arguments: dict | None, output: dict,
                status: str, duration_ms: int) -> None:
        self._seq += 1
        session.add(
            AgentStep(
                run_id=run.id,
                seq=self._seq,
                kind=StepKind.tool_call,
                name=name,
                status=status,
                input=json.loads(json.dumps(arguments or {}, default=str)),
                output=json.loads(json.dumps(output, default=str)),
                duration_ms=duration_ms,
            )
        )
        session.commit()


def build_server(app: NeoErpMcp) -> Server:
    """Wrap a NeoErpMcp in an MCP server. The database work runs in a worker thread."""

    async def on_list_tools(ctx, params) -> types.ListToolsResult:
        return types.ListToolsResult(tools=app.list_tools())

    async def on_call_tool(ctx, params: types.CallToolRequestParams) -> types.CallToolResult:
        output, is_error = await anyio.to_thread.run_sync(app.call_tool, params.name, params.arguments)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=json.dumps(output, default=str))],
            structured_content=json.loads(json.dumps(output, default=str)),
            is_error=is_error,
        )

    @asynccontextmanager
    async def lifespan(_server: Server) -> AsyncIterator[dict]:
        try:
            yield {}
        finally:
            await anyio.to_thread.run_sync(app.close)

    return Server(
        SERVER_NAME,
        version="0.1.0",
        title="Neo ERP",
        instructions=INSTRUCTIONS,
        lifespan=lifespan,
        on_list_tools=on_list_tools,
        on_call_tool=on_call_tool,
    )


async def serve_stdio(server: Server) -> None:
    from mcp.server.stdio import stdio_server

    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


def main() -> None:
    from neo_erp.db import get_engine, init_db
    from neo_erp.logging_config import configure_logging

    settings = get_settings()
    configure_logging(settings.log_level, stream=sys.stderr)  # stdout carries the MCP protocol
    init_db()
    app = NeoErpMcp.from_settings(settings, lambda: Session(get_engine()))
    log.info("mcp_server_ready", extra={"tools": [t.name for t in app.visible_tools()]})
    anyio.run(serve_stdio, build_server(app))


if __name__ == "__main__":
    main()
