"""Agent routes: list agents, check the model, start a run, read the audit trail, and decide approvals."""

import time

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlmodel import Session, col, select

from neo_erp.agent import scope, tools
from neo_erp.agent.llm import LLMError, LLMRequest, build_llm_client
from neo_erp.agent.runner import AgentRunner, RunLimits, approvals_for_run
from neo_erp.config import get_settings
from neo_erp.db import get_engine, get_session
from neo_erp.models import AgentRun, AgentStep, ApprovalStatus, utcnow
from neo_erp.schemas import AgentRunCreate, ApprovalDecision
from neo_erp.services import approvals

router = APIRouter(tags=["agent"])


def get_runner(request: Request) -> AgentRunner:
    """Build the runner once per app. Tests override this dependency with a scripted model."""
    if not hasattr(request.app.state, "runner"):
        settings = get_settings()
        request.app.state.runner = AgentRunner(
            session_factory=lambda: Session(get_engine()),
            llm=build_llm_client(settings),
            settings=settings,
        )
    return request.app.state.runner


def run_view(session: Session, run: AgentRun, with_steps: bool = True) -> dict:
    data = run.model_dump(mode="json")
    data["approvals"] = [a.model_dump(mode="json") for a in approvals_for_run(session, run.id)]
    if with_steps:
        steps = session.exec(select(AgentStep).where(AgentStep.run_id == run.id).order_by(col(AgentStep.seq)))
        data["steps"] = [s.model_dump(mode="json", exclude={"run_id"}) for s in steps]
    return data


OFFLINE_PROVIDERS = {"mock", "scripted"}


def _agent_view(profile: scope.AgentProfile, runner: AgentRunner) -> dict:
    if profile is scope.MCP_CLIENT:
        return _mcp_view(profile, runner.settings)
    agent_tools = [t for t in tools.TOOLS.values() if t.name == tools.SUBMIT_REPORT or t.permission in profile.permissions]
    return _profile_view(profile) | {
        "kind": "agent",
        "provider": runner.llm.provider,
        "model": runner.llm.model,
        "run_options": [
            {"option": "read_only", "effect": "Removes every write permission for that run, so it can look but not draft."},
            {"option": "customer_code", "effect": "Drafts are only allowed for that one customer."},
        ],
        "limits": RunLimits.from_settings(runner.settings).__dict__,
        "tools": [tools.tool_definition(t) for t in agent_tools],
    }


def _mcp_view(profile: scope.AgentProfile, settings) -> dict:
    """The MCP server: an outside client brings its own model and calls the same tools."""
    from neo_erp.mcp_server import mcp_run_scope

    run_scope = mcp_run_scope(lambda: Session(get_engine()), read_only=settings.mcp_read_only,
                              customer_code=settings.mcp_customer_code)
    return _profile_view(profile) | {
        "kind": "mcp",
        "provider": "mcp",
        "model": "the MCP client's own model",
        "connect": "python -m neo_erp.mcp_server",
        "run_options": [
            {"option": "NEO_ERP_MCP_READ_ONLY", "effect": "Hides and refuses every write tool."},
            {"option": "NEO_ERP_MCP_CUSTOMER_CODE", "effect": "Drafts are only allowed for that one customer."},
        ],
        "settings": {"read_only": settings.mcp_read_only, "customer_code": settings.mcp_customer_code},
        "limits": {"max_tool_calls": settings.mcp_max_tool_calls},
        "tools": [tools.tool_definition(t) for t in tools.visible_tools(run_scope) if t.name != tools.SUBMIT_REPORT],
    }


def _profile_view(profile: scope.AgentProfile) -> dict:
    return {
        "name": profile.name,
        "identity": profile.identity,
        "title": profile.title or profile.name,
        "description": profile.description,
        "permissions": sorted(profile.permissions),
        "read_permissions": sorted(profile.permissions & scope.READ_PERMISSIONS),
        "write_permissions": sorted(profile.permissions & scope.WRITE_PERMISSIONS),
        "human_only": [{"permission": p, "action": a} for p, a in scope.HUMAN_ONLY_ACTIONS],
    }


@router.get("/agent/agents")
def list_agents(runner: AgentRunner = Depends(get_runner)):
    """Every agent, the model it runs on, its tools (with the definition the model sees) and its permissions."""
    return [_agent_view(p, runner) for p in scope.AGENTS.values()]


@router.post("/agent/model-check")
def model_check(runner: AgentRunner = Depends(get_runner)):
    """Send one tiny request to the configured model and report whether it answered.

    This is the proof the model is live: a real round trip, with the model id and
    token counts the provider sent back. The API key is never returned or logged.
    """
    llm = runner.llm
    result = {"provider": llm.provider, "model": llm.model, "checked_at": utcnow().isoformat()}
    if llm.provider in OFFLINE_PROVIDERS:
        return result | {"live": False, "message": "No model is configured, so the app uses its offline mock. "
                                                   "Set ANTHROPIC_API_KEY to use Claude."}
    started = time.perf_counter()
    try:
        response = llm.complete(LLMRequest(
            system="You are a health check. Reply with the single word OK.",
            messages=[{"role": "user", "text": "Are you there?"}],
        ))
    except LLMError as exc:
        return result | {"live": False, "latency_ms": int((time.perf_counter() - started) * 1000),
                         "message": _scrub(str(exc), runner)[:300]}
    return result | {
        "live": True,
        "latency_ms": int((time.perf_counter() - started) * 1000),
        "reply": response.text[:200],
        "input_tokens": response.input_tokens,
        "output_tokens": response.output_tokens,
    }


def _scrub(text: str, runner: AgentRunner) -> str:
    """Belt and braces: never echo a key back, even if a provider puts it in an error."""
    for key in (runner.settings.anthropic_api_key, runner.settings.openai_api_key):
        if key:
            text = text.replace(key, "[hidden]")
    return text


@router.post("/agent/runs", status_code=201)
def start_run(
    body: AgentRunCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    runner: AgentRunner = Depends(get_runner),
    session: Session = Depends(get_session),
):
    """Run the order desk agent synchronously and return the full run with its steps."""
    run_id = runner.run(
        body.request,
        requested_by=body.requested_by,
        read_only=body.read_only,
        customer_code=body.customer_code,
        idempotency_key=idempotency_key,
    )
    return run_view(session, session.get(AgentRun, run_id))


@router.get("/agent/runs")
def list_runs(limit: int = 20, session: Session = Depends(get_session)):
    runs = session.exec(select(AgentRun).order_by(col(AgentRun.started_at).desc()).limit(limit))
    return [run_view(session, r, with_steps=False) for r in runs]


@router.get("/agent/runs/{run_id}")
def get_run(run_id: str, session: Session = Depends(get_session)):
    run = session.get(AgentRun, run_id)
    if run is None:
        raise HTTPException(404, f"No run {run_id}.")
    return run_view(session, run)


@router.get("/approvals")
def list_approvals(status: ApprovalStatus | None = None, session: Session = Depends(get_session)):
    return approvals.list_approvals(session, status)


@router.post("/approvals/{approval_id}/approve")
def approve(approval_id: int, body: ApprovalDecision, session: Session = Depends(get_session)):
    return approvals.decide(session, approval_id, approve=True, decided_by=body.decided_by, note=body.note)


@router.post("/approvals/{approval_id}/reject")
def reject(approval_id: int, body: ApprovalDecision, session: Session = Depends(get_session)):
    return approvals.decide(session, approval_id, approve=False, decided_by=body.decided_by, note=body.note)
