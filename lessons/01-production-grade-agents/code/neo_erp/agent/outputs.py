"""Structured output: the agent must finish by calling `submit_report`.

Using a tool for the final answer means the model's answer arrives as JSON
that we validate with Pydantic, instead of free text we would have to parse.
"""

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class Outcome(str, Enum):
    drafted_for_approval = "drafted_for_approval"  # a draft order is waiting for a person
    reorders_proposed = "reorders_proposed"  # reorder proposals are waiting for a person
    cannot_fulfil = "cannot_fulfil"  # the request cannot be met from stock
    answered = "answered"  # a question answered, nothing drafted
    needs_human = "needs_human"  # the agent is unsure and hands over


class AgentReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: Outcome
    summary: str = Field(min_length=1, max_length=2000, description="Plain-English answer for the person.")
    approval_ids: list[int] = Field(
        default_factory=list, description="Approval ids created in this run that a person should review."
    )
    open_questions: list[str] = Field(default_factory=list, max_length=10)
