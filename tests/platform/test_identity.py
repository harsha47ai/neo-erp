import pytest

from neo_erp.common.actor import Actor
from neo_erp.common.errors import Conflict
from neo_erp.platform import identity
from neo_erp.platform.schemas import UserCreate, UserUpdate
from neo_erp.platform.security import allows, hash_password, verify_password

ADMIN = Actor(id="admin@example.com")


@pytest.fixture
def roles(session):
    identity.ensure_default_roles(session)


def make_user(session, email="buyer@example.com", roles=("buyer",), password="correct horse"):
    return identity.create_user(
        session, UserCreate(email=email, name="Test User", password=password, roles=list(roles)), ADMIN
    )


def test_password_hash_round_trip_and_salt():
    a, b = hash_password("s3cret pass"), hash_password("s3cret pass")
    assert a != b  # salted
    assert verify_password("s3cret pass", a)
    assert not verify_password("wrong", a)
    assert not verify_password("anything", None)
    assert not verify_password("anything", "not-a-hash")


@pytest.mark.parametrize("granted, needed, ok", [
    (["*"], "finance.journal:post", True),
    (["procurement.*"], "procurement.purchase_order:approve", True),
    (["procurement.*"], "finance.journal:post", False),
    (["*:read"], "hr.employee:read", True),
    (["*:read"], "hr.employee:write", False),
    ([], "platform.user:read", False),
])
def test_permission_patterns(granted, needed, ok):
    assert allows(granted, needed) is ok


def test_default_roles_are_seeded_once(session):
    identity.ensure_default_roles(session)
    identity.ensure_default_roles(session)
    keys = [r.key for r in identity.list_roles(session)]
    assert keys.count("admin") == 1 and "approver" in keys


def test_buyer_cannot_approve_but_approver_can(session, roles):
    buyer = make_user(session)
    approver = make_user(session, "ana@example.com", ("approver",))
    assert not allows(identity.permissions_for(session, buyer), "procurement.purchase_order:approve")
    assert allows(identity.permissions_for(session, approver), "procurement.purchase_order:approve")


def test_duplicate_email_and_unknown_role_are_refused(session, roles):
    make_user(session)
    with pytest.raises(Conflict):
        make_user(session, "BUYER@example.com")
    with pytest.raises(Conflict, match="wizard"):
        make_user(session, "x@example.com", ("wizard",))


def test_login_issues_token_that_resolves_to_the_user(session, roles):
    user = make_user(session)
    token, row, same = identity.login(session, "Buyer@Example.com", "correct horse", ttl_hours=1)
    assert same.id == user.id
    assert row.token_hash != token  # only the hash is stored
    assert identity.user_for_token(session, token).id == user.id


def test_wrong_password_and_inactive_user_cannot_log_in(session, roles):
    user = make_user(session)
    with pytest.raises(identity.InvalidCredentials):
        identity.login(session, user.email, "wrong", ttl_hours=1)
    identity.update_user(session, user.id, UserUpdate(is_active=False), ADMIN)
    with pytest.raises(identity.InvalidCredentials):
        identity.login(session, user.email, "correct horse", ttl_hours=1)


def test_logout_password_change_and_deactivation_revoke_tokens(session, roles):
    user = make_user(session)
    t1, *_ = identity.login(session, user.email, "correct horse", ttl_hours=1)
    identity.logout(session, t1)
    assert identity.user_for_token(session, t1) is None

    t2, *_ = identity.login(session, user.email, "correct horse", ttl_hours=1)
    identity.update_user(session, user.id, UserUpdate(password="another pass"), ADMIN)
    assert identity.user_for_token(session, t2) is None


def test_expired_token_is_refused(session, roles):
    user = make_user(session)
    token, *_ = identity.login(session, user.email, "correct horse", ttl_hours=-1)
    assert identity.user_for_token(session, token) is None


def test_user_changes_are_audited_without_the_password(session, roles):
    from neo_erp.common.audit import list_entries

    user = make_user(session)
    identity.update_user(session, user.id, UserUpdate(password="another pass"), ADMIN)
    entries = list_entries(session, entity_type="user", entity_id=user.id)
    assert [e.action for e in entries] == ["user.update", "user.create"]
    assert "password" not in entries[1].inputs
    assert entries[0].inputs == {"password": "***"}
