# Exercise: add a guarded write tool and prove it is safe

## Goal

Give the order desk agent one new ability, a **draft quote**, with the same production guardrails as the existing tools. Then prove with tests that the guardrails hold.

A quote is like a draft order, but it can be drafted even when stock is short, and it shows the earliest date each line could ship.

## Steps

1. **Service layer.** In `services/sales.py` (or a new `services/quotes.py`), add a `Quote` table in `models.py` and a function that builds a quote from a customer code and lines. Use `inventory.check_availability` to fill in the earliest ship date per line. Make it idempotent on a key, like `build_draft_order`.
2. **Approval.** Add a new `ApprovalKind`, `send_quote`, and handle it in `approvals.decide`. Approving marks the quote as sent; rejecting marks it as withdrawn.
3. **Permission.** Add `quote:draft` to `agent/scope.py` and give it to the `ORDER_DESK` profile.
4. **Tool.** Add a `draft_quote` tool in `agent/tools.py` with a strict Pydantic input model, the `quote:draft` permission and `writes=True`.
5. **Tests.** In `tests/test_agent.py`, using `ScriptedLLM`, show that:
   - a quote is drafted and an approval is pending,
   - a `read_only` run cannot draft a quote,
   - the same `draft_quote` call twice in one run creates one quote,
   - the model cannot mark a quote as sent by passing an extra field.
6. **Mock mode (optional).** Teach `DemoOrderDeskLLM` to draft a quote when stock is short instead of only reporting the shortfall.

## Hints

- Follow `draft_order_for_approval` in `services/workflows.py`. The tool should stay a thin wrapper.
- You do not need to touch `runner.py`. If you find yourself changing it, ask whether the change belongs in the service layer instead.
- `tool_steps(steps)` in the tests gives you a quick `(name, status)` list to assert on.

## Stretch goals

- **Real identity.** Replace `decided_by` in the request body with a value from an authentication dependency, and reject approvals by the same person who requested the run.
- **Background runs.** Make `POST /agent/runs` return `202` straight away and run the agent in a background task. Clients poll `GET /agent/runs/{id}`.
- **Per-tool limits.** Allow at most two write calls per run, and hand off if the agent tries a third.

## What done looks like

- `python -m pytest` passes, including your four new tests.
- In mock mode or with a real model, a run that drafts a quote shows a `draft_quote` tool step and a pending `send_quote` approval in `GET /agent/runs/{id}`.
- Nothing becomes "sent" until a person approves it at `/approvals/{id}/approve`.
