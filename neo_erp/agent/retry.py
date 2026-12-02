"""Retries with exponential backoff and jitter for model calls."""

import logging
import random
import time
from collections.abc import Callable
from typing import TypeVar

from neo_erp.agent.llm import TransientLLMError

T = TypeVar("T")
log = logging.getLogger("neo_erp.agent")


def call_with_retries(
    fn: Callable[[], T],
    *,
    max_attempts: int,
    base_delay: float,
    max_delay: float = 20.0,
    sleep: Callable[[float], None] = time.sleep,
    on_retry: Callable[[int, Exception, float], None] | None = None,
) -> T:
    """Call `fn`, retrying only on TransientLLMError.

    Delay doubles each attempt (1s, 2s, 4s, ...) with random jitter so many
    clients that failed together do not all retry at the same moment.
    """
    attempt = 1
    while True:
        try:
            return fn()
        except TransientLLMError as exc:
            if attempt >= max_attempts:
                raise
            delay = min(max_delay, base_delay * 2 ** (attempt - 1)) * random.uniform(0.8, 1.2)
            log.warning("model_call_retry", extra={"attempt": attempt, "delay_s": round(delay, 2), "error": str(exc)})
            if on_retry:
                on_retry(attempt, exc, delay)
            sleep(delay)
            attempt += 1
