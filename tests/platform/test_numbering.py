import pytest

from neo_erp.platform.numbering import next_number


def test_numbers_count_up_per_prefix_and_year(session):
    assert next_number(session, "SO", year=2026) == "SO-2026-00001"
    assert next_number(session, "SO", year=2026) == "SO-2026-00002"
    assert next_number(session, "PO", year=2026) == "PO-2026-00001"
    assert next_number(session, "SO", year=2027) == "SO-2027-00001"


def test_prefix_is_normalised(session):
    assert next_number(session, " inv ", year=2026, width=3) == "INV-2026-001"


@pytest.mark.parametrize("prefix", ["", "S-O", "SO 1", "SO;DROP"])
def test_bad_prefix_is_refused(session, prefix):
    with pytest.raises(ValueError):
        next_number(session, prefix)


def test_a_number_is_never_handed_out_twice_across_transactions(engine):
    """Two separate connections each take a number; they must differ."""
    from sqlalchemy import text
    from sqlalchemy.orm import Session

    taken = []
    for _ in range(2):
        with Session(engine) as s:
            taken.append(next_number(s, "ZZTEST", year=1999))
            s.commit()
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM platform.document_sequence WHERE key = 'ZZTEST'"))
    assert taken == ["ZZTEST-1999-00001", "ZZTEST-1999-00002"]
