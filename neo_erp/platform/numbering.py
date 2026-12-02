"""Human-readable document numbers such as SO-2026-00001.

Numbers come from platform.document_sequence with one atomic upsert, so two
transactions never get the same number. A number taken by a transaction that
later rolls back is not reused; numbering has gaps, never duplicates.
"""

from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session

_NEXT = text(
    """
    INSERT INTO platform.document_sequence (key, year, last_value)
    VALUES (:key, :year, 1)
    ON CONFLICT (key, year)
    DO UPDATE SET last_value = platform.document_sequence.last_value + 1
    RETURNING last_value
    """
)


def next_number(session: Session, prefix: str, *, year: int | None = None, width: int = 5) -> str:
    """Return the next number for `prefix`, for example next_number(s, "SO") -> "SO-2026-00001"."""
    prefix = prefix.strip().upper()
    if not prefix.isalnum():
        raise ValueError("prefix must be letters and digits only")
    year = year or date.today().year
    value = session.execute(_NEXT, {"key": prefix, "year": year}).scalar_one()
    return f"{prefix}-{year}-{value:0{width}d}"
