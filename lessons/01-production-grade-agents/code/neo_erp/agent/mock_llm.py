"""Offline stand-ins for a real model.

- ScriptedLLM: returns a fixed list of responses. Used in tests to force exact
  tool calls (including bad ones) and check how the runner reacts.
- DemoOrderDeskLLM: a small rule-based "model" for mock mode. It reads the
  request and the tool results so far and picks the next tool call, so you can
  run the whole app and watch the audit trail with no API key.

Neither is intelligent. They exist so the guardrails can be tested and
demonstrated without network access or cost.
"""

import json
import re
from datetime import date, timedelta

from neo_erp.agent.llm import LLMRequest, LLMResponse, ToolCall
from neo_erp.models import utcnow


def _approx_tokens(text: str) -> int:
    # Rough estimate (about 4 characters per token) so mock runs show non-zero usage.
    return max(1, len(text) // 4)


class ScriptedLLM:
    provider = "scripted"
    model = "scripted-test-model"

    def __init__(self, script: list):
        self.script = list(script)
        self.requests: list[LLMRequest] = []

    def complete(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if not self.script:
            raise AssertionError("ScriptedLLM ran out of responses")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def tool_call(name: str, input: dict, call_id: str | None = None, tokens: tuple[int, int] = (100, 20)) -> LLMResponse:
    """Helper for tests: a response with one tool call."""
    return LLMResponse(
        text="",
        tool_calls=[ToolCall(call_id or f"call_{name}", name, input)],
        stop_reason="tool_use",
        input_tokens=tokens[0],
        output_tokens=tokens[1],
    )


WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


class DemoOrderDeskLLM:
    provider = "mock"
    model = "mock-order-desk"

    def complete(self, request: LLMRequest) -> LLMResponse:
        text = request.messages[0]["text"]
        done = self._results_by_tool(request.messages)
        call = self._next_call(text, done)
        prompt_size = len(request.system) + sum(len(json.dumps(m, default=str)) for m in request.messages)
        return LLMResponse(
            text="",
            tool_calls=[ToolCall(f"mock_{len(request.messages)}", call[0], call[1])],
            stop_reason="tool_use",
            input_tokens=max(1, prompt_size // 4),
            output_tokens=_approx_tokens(json.dumps(call[1])),
        )

    # -------------------------------------------------------------- planning

    def _next_call(self, text: str, done: dict[str, list[dict]]) -> tuple[str, dict]:
        lower = text.lower()
        if re.search(r"run out|running out|stock-?out|reorder", lower):
            return self._reorder_flow(lower, done)
        lines = re.findall(r"(\d+)\s*(?:units?\s+)?(?:of\s+)?(SKU-\d+)", text, flags=re.IGNORECASE)
        if lines:
            return self._order_flow(text, [(sku.upper(), int(q)) for q, sku in lines], done)
        return _report("needs_human", "I can check order requests and stock-outs. Please rephrase the request.")

    def _order_flow(self, text: str, lines: list[tuple[str, int]], done: dict) -> tuple[str, dict]:
        line_dicts = [{"sku": s, "quantity": q} for s, q in lines]
        if "find_customer" not in done:
            match = re.search(r"customer\s+([A-Z][\w&.-]*)", text, flags=re.IGNORECASE)
            return "find_customer", {"query": match.group(1) if match else "unknown"}

        customers = done["find_customer"][-1].get("customers", [])
        if len(customers) != 1:
            return _report("needs_human", "I could not match the customer to exactly one account.",
                           questions=["Which customer account should this order use?"])

        if "check_availability" not in done:
            return "check_availability", {"lines": line_dicts}

        availability = done["check_availability"][-1]
        if not availability.get("fully_available"):
            short = [l for l in availability["lines"] if l["shortfall"] > 0]
            detail = "; ".join(
                f"{l['sku']}: requested {l['requested']}, on hand {l['on_hand']}, "
                f"short {l['shortfall']}, earliest restock {l['earliest_restock_date']}"
                for l in short
            )
            return _report("cannot_fulfil", f"We cannot fulfil this from current stock. {detail}.")

        if "draft_sales_order" not in done:
            args = {"customer_code": customers[0]["code"], "lines": line_dicts}
            due = _resolve_date(text)
            if due:
                args["requested_date"] = due.isoformat()
            return "draft_sales_order", args

        draft = done["draft_sales_order"][-1]
        if "error" in draft:
            return _report("needs_human", f"Drafting failed: {draft.get('message', draft['error'])}")
        order = draft["order"]
        return _report(
            "drafted_for_approval",
            f"All lines are in stock. Drafted {order['reference']} for {order['customer']['name']} "
            f"(total {order['total_cents'] / 100:.2f}). It is waiting for approval {draft['approval_id']}.",
            approvals=[draft["approval_id"]],
        )

    def _reorder_flow(self, lower: str, done: dict) -> tuple[str, dict]:
        if "sales_velocity" not in done:
            horizon = 14
            if m := re.search(r"(\d+)\s*weeks?", lower):
                horizon = int(m.group(1)) * 7
            elif m := re.search(r"(\d+)\s*days?", lower):
                horizon = int(m.group(1))
            return "sales_velocity", {"horizon_days": horizon}

        velocity = done["sales_velocity"][-1]
        at_risk = [p for p in velocity["products"] if p["runs_out_within_horizon"]]
        proposed = {r["proposal"]["sku"] for r in done.get("propose_reorder", []) if "proposal" in r}
        for p in at_risk:
            if p["sku"] not in proposed:
                return "propose_reorder", {
                    "sku": p["sku"],
                    "quantity": p["suggested_reorder_qty"],
                    "reason": f"{p['days_of_cover']} days of cover at {p['avg_daily_units']} units/day",
                }
        if not at_risk:
            return _report("answered", f"No products run out in the next {velocity['horizon_days']} days.")
        approvals = [r["approval_id"] for r in done.get("propose_reorder", []) if "approval_id" in r]
        names = ", ".join(f"{p['sku']} ({p['days_of_cover']} days)" for p in at_risk)
        return _report("reorders_proposed",
                       f"{len(at_risk)} products run out within {velocity['horizon_days']} days: {names}. "
                       f"Reorder proposals are waiting for approval.", approvals=approvals)

    # -------------------------------------------------------------- helpers

    @staticmethod
    def _results_by_tool(messages: list[dict]) -> dict[str, list[dict]]:
        """Map tool name -> list of parsed results, in order."""
        names: dict[str, str] = {}
        out: dict[str, list[dict]] = {}
        for m in messages:
            if m["role"] == "assistant":
                for c in m.get("tool_calls", []):
                    names[c.id] = c.name
            elif m["role"] == "tool_results":
                for r in m["results"]:
                    name = names.get(r["tool_call_id"], "?")
                    try:
                        out.setdefault(name, []).append(json.loads(r["content"]))
                    except json.JSONDecodeError:
                        out.setdefault(name, []).append({"error": "unparseable"})
        return out


def _report(outcome: str, summary: str, approvals: list[int] | None = None,
            questions: list[str] | None = None) -> tuple[str, dict]:
    return "submit_report", {
        "outcome": outcome,
        "summary": summary,
        "approval_ids": approvals or [],
        "open_questions": questions or [],
    }


def _resolve_date(text: str, today: date | None = None) -> date | None:
    """Turn "by Friday" into the next Friday's date (today counts if it is Friday)."""
    today = today or utcnow().date()
    lower = text.lower()
    for i, day in enumerate(WEEKDAYS):
        if re.search(rf"\b{day}\b", lower):
            return today + timedelta(days=(i - today.weekday()) % 7)
    return None
