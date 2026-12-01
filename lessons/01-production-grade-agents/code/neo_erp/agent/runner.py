"""The agent run loop, with the production concerns made explicit.

One run:
  1. Create an AgentRun record with its frozen scope and limits.
  2. Loop: check limits -> call the model (with retries) -> record the call ->
     run each requested tool (permission check, input validation, idempotency,
     graceful errors) -> record each tool call -> send results back.
  3. Stop when the model submits a valid report, or hand off to a person when
     a limit is hit, the model fails, or the agent asks for help.

Every step is written to agent_steps as it happens, so the trail survives a crash.
"""

import hashlib
import json
import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass

from pydantic import ValidationError
from sqlmodel import Session, select

from neo_erp.agent import tools as toolbox
from neo_erp.agent.llm import LLMClient, LLMError, LLMRequest, LLMResponse, ToolCall, ToolSchema
from neo_erp.agent.outputs import AgentReport, Outcome
from neo_erp.agent.prompts import build_system_prompt, wrap_request
from neo_erp.agent.retry import call_with_retries
from neo_erp.agent.scope import ORDER_DESK, AgentProfile, RunScope
from neo_erp.config import Settings
from neo_erp.models import AgentRun, AgentStep, Approval, RunStatus, StepKind, utcnow
from neo_erp.services.errors import BusinessError

log = logging.getLogger("neo_erp.agent")

MAX_TOOL_RESULT_CHARS = 8_000


@dataclass(frozen=True)
class RunLimits:
    max_tool_calls: int
    max_model_calls: int
    timeout_seconds: float
    max_tokens: int
    max_cost_usd: float

    @classmethod
    def from_settings(cls, s: Settings) -> "RunLimits":
        return cls(s.max_tool_calls, s.max_model_calls, s.run_timeout_seconds, s.max_tokens_per_run, s.max_cost_usd_per_run)


class HandOff(Exception):
    """Raised inside the loop to stop the run and hand it to a person."""


class AgentRunner:
    def __init__(
        self,
        *,
        session_factory: Callable[[], Session],
        llm: LLMClient,
        settings: Settings,
        profile: AgentProfile = ORDER_DESK,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.session_factory = session_factory
        self.llm = llm
        self.settings = settings
        self.profile = profile
        self.clock = clock
        self.sleep = sleep

    # ------------------------------------------------------------------ public

    def run(
        self,
        request: str,
        *,
        requested_by: str,
        read_only: bool = False,
        customer_code: str | None = None,
        limits: RunLimits | None = None,
        idempotency_key: str | None = None,
    ) -> str:
        """Run the agent and return the run id."""
        with self.session_factory() as session:
            if idempotency_key:
                existing = session.exec(select(AgentRun).where(AgentRun.idempotency_key == idempotency_key)).first()
                if existing:
                    return existing.id

            run_scope = RunScope.for_run(self.profile, read_only=read_only, customer_code=customer_code)
            limits = limits or RunLimits.from_settings(self.settings)
            run = AgentRun(
                id=str(uuid.uuid4()),
                agent_name=self.profile.name,
                request=request,
                requested_by=requested_by,
                provider=self.llm.provider,
                model=self.llm.model,
                scope=sorted(run_scope.permissions) + ([f"customer:{run_scope.customer_code}"] if run_scope.customer_code else []),
                limits=asdict(limits),
                idempotency_key=idempotency_key,
            )
            session.add(run)
            session.commit()
            log.info("run_started", extra={"run_id": run.id, "agent": self.profile.name, "requested_by": requested_by})

            loop = _RunLoop(self, session, run, run_scope, limits)
            loop.execute()
            return run.id


class _RunLoop:
    """State for a single run. Kept separate so the runner itself holds no per-run state."""

    def __init__(self, runner: AgentRunner, session: Session, run: AgentRun, run_scope: RunScope, limits: RunLimits):
        self.r = runner
        self.session = session
        self.run = run
        self.run_scope = run_scope
        self.limits = limits
        self.seq = 0
        self.started = runner.clock()
        self.visible = toolbox.visible_tools(run_scope)
        self.tool_schemas = [ToolSchema(t.name, t.description, t.json_schema()) for t in self.visible]
        self.system = build_system_prompt(utcnow().date())
        self.messages: list[dict] = [{"role": "user", "text": wrap_request(run.request)}]
        self.created_approvals: set[int] = set()

    # ------------------------------------------------------------------ loop

    def execute(self) -> None:
        nudged = False
        try:
            while True:
                self._check_limits_before_model_call()
                response = self._call_model()
                self.messages.append(
                    {"role": "assistant", "text": response.text, "tool_calls": response.tool_calls, "raw": response.raw}
                )
                self._check_budget()

                if not response.tool_calls:
                    if nudged:
                        raise HandOff("The agent stopped without submitting a report.")
                    nudged = True
                    self.messages.append({"role": "user", "text": "Please finish by calling submit_report."})
                    continue

                results = []
                for call in response.tool_calls:
                    self._check_limits_before_tool_call()
                    if call.name == toolbox.SUBMIT_REPORT:
                        report, error = self._validate_report(call)
                        if report:
                            self._finish(report)
                            return
                        results.append(self._tool_result(call, error, is_error=True))
                    else:
                        output, is_error = self._run_tool(call)
                        results.append(self._tool_result(call, output, is_error))
                self.messages.append({"role": "tool_results", "results": results})
        except HandOff as stop:
            self._hand_off(str(stop))
        except Exception as exc:  # last line of defence: never leave a run "running"
            log.exception("run_failed", extra={"run_id": self.run.id})
            self.session.rollback()
            self._record(StepKind.error, "unexpected_error", status="error", output={"message": str(exc)})
            self._end(RunStatus.failed, handoff_reason=f"Unexpected error: {exc}")

    # ------------------------------------------------------------------ limits

    def _elapsed(self) -> float:
        return self.r.clock() - self.started

    def _check_limits_before_model_call(self) -> None:
        if self.run.model_calls >= self.limits.max_model_calls:
            raise HandOff(f"Model call limit reached ({self.limits.max_model_calls}).")
        if self._elapsed() >= self.limits.timeout_seconds:
            raise HandOff(f"Run timed out after {self.limits.timeout_seconds:.0f}s.")

    def _check_limits_before_tool_call(self) -> None:
        if self.run.tool_calls >= self.limits.max_tool_calls:
            raise HandOff(f"Tool call limit reached ({self.limits.max_tool_calls}).")
        if self._elapsed() >= self.limits.timeout_seconds:
            raise HandOff(f"Run timed out after {self.limits.timeout_seconds:.0f}s.")

    def _check_budget(self) -> None:
        tokens = self.run.input_tokens + self.run.output_tokens
        if tokens > self.limits.max_tokens:
            raise HandOff(f"Token budget exceeded ({tokens} > {self.limits.max_tokens}).")
        if self.run.estimated_cost_usd > self.limits.max_cost_usd:
            raise HandOff(
                f"Cost budget exceeded (${self.run.estimated_cost_usd:.4f} > ${self.limits.max_cost_usd:.2f})."
            )

    # ------------------------------------------------------------------ model

    def _call_model(self) -> LLMResponse:
        request = LLMRequest(system=self.system, messages=list(self.messages), tools=self.tool_schemas)
        started = time.perf_counter()

        def on_retry(attempt: int, exc: Exception, delay: float) -> None:
            self._record(StepKind.error, "model_retry", status="error",
                         output={"attempt": attempt, "retry_in_s": round(delay, 2), "error": str(exc)[:500]})

        try:
            response = call_with_retries(
                lambda: self.r.llm.complete(request),
                max_attempts=self.r.settings.model_max_retries,
                base_delay=self.r.settings.retry_base_delay_seconds,
                sleep=self.r.sleep,
                on_retry=on_retry,
            )
        except LLMError as exc:
            raise HandOff(f"Model unavailable: {exc}") from exc

        cost = self._cost(response.input_tokens, response.output_tokens)
        self.run.model_calls += 1
        self.run.input_tokens += response.input_tokens
        self.run.output_tokens += response.output_tokens
        self.run.estimated_cost_usd = round(self.run.estimated_cost_usd + cost, 6)
        self._record(
            StepKind.model_call,
            self.r.llm.model,
            output={
                "stop_reason": response.stop_reason,
                "text": response.text,
                "tool_calls": [{"name": c.name, "input": c.input} for c in response.tool_calls],
                "estimated_cost_usd": round(cost, 6),
            },
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
        log.info(
            "model_call",
            extra={
                "run_id": self.run.id,
                "model": self.r.llm.model,
                "input_tokens": response.input_tokens,
                "output_tokens": response.output_tokens,
                "tool_calls": [c.name for c in response.tool_calls],
            },
        )
        return response

    def _cost(self, input_tokens: int, output_tokens: int) -> float:
        s = self.r.settings
        return input_tokens / 1_000_000 * s.price_input_per_mtok + output_tokens / 1_000_000 * s.price_output_per_mtok

    # ------------------------------------------------------------------ tools

    def _run_tool(self, call: ToolCall) -> tuple[dict, bool]:
        """Run one tool call. Always returns a result for the model, never raises."""
        self.run.tool_calls += 1
        self.session.add(self.run)
        self.session.commit()  # count the call even if the tool fails and we roll back
        started = time.perf_counter()
        tool = toolbox.TOOLS.get(call.name)

        # 1. Permission check, in code. The visible tool list is a convenience; this is the guard.
        if tool is None or tool.handler is None:
            return self._tool_done(call, {"error": "unknown_tool", "message": f"There is no tool named {call.name}."},
                                   "denied", started)
        if not self.run_scope.allows(tool.permission):
            return self._tool_done(call, {"error": "permission_denied",
                                          "message": f"This run is not allowed to use {call.name}."}, "denied", started)

        # 2. Input validation.
        try:
            args = tool.input_model.model_validate(call.input)
        except ValidationError as exc:
            errors = [{"field": ".".join(map(str, e["loc"])), "problem": e["msg"]} for e in exc.errors()]
            return self._tool_done(call, {"error": "invalid_input", "details": errors}, "error", started)

        # 3. Idempotency: the same write with the same input in the same run is done once.
        key = None
        if tool.writes:
            digest = hashlib.sha256(f"{self.run.id}|{tool.name}|{args.model_dump_json()}".encode()).hexdigest()
            key = digest[:32]

        # 4. Execute through the service layer; business errors go back to the model.
        ctx = toolbox.ToolContext(self.session, self.run.id, self.r.profile.identity, self.run_scope, key)
        try:
            output = tool.handler(ctx, args)
        except BusinessError as exc:
            self.session.rollback()
            return self._tool_done(call, exc.to_dict(), "error", started)
        except Exception:
            self.session.rollback()
            log.exception("tool_crashed", extra={"run_id": self.run.id, "tool": call.name})
            return self._tool_done(call, {"error": "internal_error", "message": "The tool failed unexpectedly."},
                                   "error", started)

        if "approval_id" in output:
            self.created_approvals.add(output["approval_id"])
        return self._tool_done(call, output, "ok", started)

    def _tool_done(self, call: ToolCall, output: dict, status: str, started: float) -> tuple[dict, bool]:
        self._record(StepKind.tool_call, call.name, status=status, input=call.input, output=output,
                     duration_ms=int((time.perf_counter() - started) * 1000))
        log.info("tool_call", extra={"run_id": self.run.id, "tool": call.name, "status": status})
        return output, status != "ok"

    @staticmethod
    def _tool_result(call: ToolCall, output: dict, is_error: bool) -> dict:
        content = json.dumps(output, default=str)
        if len(content) > MAX_TOOL_RESULT_CHARS:
            content = content[:MAX_TOOL_RESULT_CHARS] + "...(truncated)"
        return {"tool_call_id": call.id, "content": content, "is_error": is_error}

    # ------------------------------------------------------------------ report

    def _validate_report(self, call: ToolCall) -> tuple[AgentReport | None, dict]:
        self.run.tool_calls += 1
        try:
            report = AgentReport.model_validate(call.input)
        except ValidationError as exc:
            errors = [{"field": ".".join(map(str, e["loc"])), "problem": e["msg"]} for e in exc.errors()]
            output = {"error": "invalid_report", "details": errors}
            self._record(StepKind.decision, toolbox.SUBMIT_REPORT, status="error", input=call.input, output=output)
            return None, output

        # The model may only point at approvals this run actually created.
        unknown = [a for a in report.approval_ids if a not in self.created_approvals]
        if unknown:
            output = {"error": "invalid_report", "message": f"Approval ids {unknown} were not created in this run."}
            self._record(StepKind.decision, toolbox.SUBMIT_REPORT, status="error", input=call.input, output=output)
            return None, output

        self._record(StepKind.decision, toolbox.SUBMIT_REPORT, input=call.input, output={"accepted": True})
        return report, {}

    def _finish(self, report: AgentReport) -> None:
        self.run.report = report.model_dump(mode="json")
        if report.outcome == Outcome.needs_human:
            self._record(StepKind.handoff, "agent_requested_handoff", output={"reason": report.summary})
            self._end(RunStatus.handed_off, handoff_reason="The agent asked for a person to take over.")
        else:
            self._end(RunStatus.completed)

    # ------------------------------------------------------------------ endings

    def _hand_off(self, reason: str) -> None:
        self.session.rollback()
        self._record(StepKind.handoff, "limit_or_failure", status="error", output={"reason": reason})
        self._end(RunStatus.handed_off, handoff_reason=reason)

    def _end(self, status: RunStatus, handoff_reason: str | None = None) -> None:
        self.run.status = status
        self.run.handoff_reason = handoff_reason
        self.run.ended_at = utcnow()
        self.session.add(self.run)
        self.session.commit()
        log.info(
            "run_finished",
            extra={
                "run_id": self.run.id,
                "status": status.value,
                "model_calls": self.run.model_calls,
                "tool_calls": self.run.tool_calls,
                "input_tokens": self.run.input_tokens,
                "output_tokens": self.run.output_tokens,
                "estimated_cost_usd": self.run.estimated_cost_usd,
                "handoff_reason": handoff_reason,
            },
        )

    # ------------------------------------------------------------------ audit

    def _record(self, kind: StepKind, name: str, *, status: str = "ok", input: dict | None = None,
                output: dict | None = None, input_tokens: int = 0, output_tokens: int = 0,
                duration_ms: int = 0) -> None:
        self.seq += 1
        self.session.add(
            AgentStep(
                run_id=self.run.id,
                seq=self.seq,
                kind=kind,
                name=name,
                status=status,
                input=json.loads(json.dumps(input, default=str)) if input is not None else None,
                output=json.loads(json.dumps(output, default=str)) if output is not None else None,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                duration_ms=duration_ms,
            )
        )
        self.session.add(self.run)  # keep counters on the run in step with the trail
        self.session.commit()


def approvals_for_run(session: Session, run_id: str) -> list[Approval]:
    return list(session.exec(select(Approval).where(Approval.run_id == run_id)))
