"""Agent routes: start a run, read the audit trail, and decide approvals."""

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlmodel import Session, col, select

from neo_erp.agent.llm import build_llm_client
from neo_erp.agent.runner import AgentRunner, approvals_for_run
from neo_erp.config import get_settings
from neo_erp.db import get_engine, get_session
from neo_erp.models import AgentRun, AgentStep, ApprovalStatus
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
