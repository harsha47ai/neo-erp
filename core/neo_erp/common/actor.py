"""Who is acting: a person, an agent or the system itself."""

from enum import StrEnum

from pydantic import BaseModel, Field


class ActorType(StrEnum):
    HUMAN = "human"
    AGENT = "agent"
    SYSTEM = "system"


class Actor(BaseModel):
    """The identity recorded in the audit log for every change.

    `id` is free text for now (for example "alice@example.com" or "po-drafter").
    Real authentication is a later lesson; until then callers declare who they are.
    """

    id: str = Field(min_length=1, max_length=200)
    type: ActorType = ActorType.HUMAN

    @property
    def is_agent(self) -> bool:
        return self.type is ActorType.AGENT


SYSTEM_ACTOR = Actor(id="system", type=ActorType.SYSTEM)
