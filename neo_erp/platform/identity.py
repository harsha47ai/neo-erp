"""People, roles and sign-in. Every change is audited; callers commit."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from neo_erp.common import audit
from neo_erp.common.actor import Actor
from neo_erp.common.errors import Conflict, NotFound
from neo_erp.platform.models import ApiToken, Role, User
from neo_erp.platform.schemas import UserCreate, UserUpdate
from neo_erp.platform.security import hash_password, new_token, token_hash, verify_password

# The roles every installation starts with. Permissions: <product>.<record>:<action>, patterns allowed.
DEFAULT_ROLES: dict[str, tuple[str, str, list[str]]] = {
    "admin": ("Administrator", "Everything, including users and roles.", ["*"]),
    "viewer": ("Viewer", "Read anything, change nothing.", ["*:read"]),
    "buyer": ("Buyer", "Suppliers and purchase orders, but not approvals.", [
        "*:read", "platform.partner:write", "procurement.supplier:write",
        "procurement.purchase_order:write", "procurement.purchase_order:submit",
    ]),
    "approver": ("Approver", "Decides purchase orders and other approvals.", [
        "*:read", "procurement.purchase_order:approve", "platform.approval:decide",
    ]),
    "sales": ("Sales", "Customers, quotations and sales orders.", [
        "*:read", "platform.partner:write", "sales.*", "crm.*",
    ]),
    "accountant": ("Accountant", "Journals, invoices, payments and reports.", ["*:read", "finance.*"]),
    "warehouse": ("Warehouse", "Stock moves, receipts and deliveries.", ["*:read", "inventory.*"]),
    "hr_manager": ("HR manager", "Employees, leave and expense claims.", ["*:read", "hr.*"]),
}


class InvalidCredentials(Exception):
    pass


def ensure_default_roles(session: Session) -> None:
    existing = set(session.scalars(select(Role.key)))
    for key, (name, description, permissions) in DEFAULT_ROLES.items():
        if key not in existing:
            session.add(Role(key=key, name=name, description=description, permissions=permissions))
    session.flush()


def list_roles(session: Session) -> list[Role]:
    return list(session.scalars(select(Role).order_by(Role.key)))


def permissions_for(session: Session, user: User) -> list[str]:
    if not user.roles:
        return []
    rows = session.scalars(select(Role.permissions).where(Role.key.in_(user.roles)))
    return sorted({p for perms in rows for p in perms})


def _check_roles(session: Session, roles: list[str]) -> None:
    known = set(session.scalars(select(Role.key)))
    unknown = sorted(set(roles) - known)
    if unknown:
        raise Conflict(f"Unknown role(s): {', '.join(unknown)}.")


def get_user(session: Session, user_id: int) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise NotFound(f"User {user_id} not found.")
    return user


def get_user_by_email(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(func.lower(User.email) == email.strip().lower()))


def list_users(session: Session) -> list[User]:
    return list(session.scalars(select(User).order_by(User.email)))


def create_user(session: Session, data: UserCreate, actor: Actor) -> User:
    if get_user_by_email(session, data.email):
        raise Conflict(f"A user with email {data.email} already exists.")
    _check_roles(session, data.roles)
    user = User(
        email=data.email, name=data.name, password_hash=hash_password(data.password),
        roles=sorted(set(data.roles)),
    )
    session.add(user)
    session.flush()
    audit.record(
        session, actor=actor, action="user.create", entity_type="user", entity_id=user.id,
        inputs=data.model_dump(exclude={"password"}), outputs={"id": user.id},
    )
    return user


def update_user(session: Session, user_id: int, data: UserUpdate, actor: Actor) -> User:
    user = get_user(session, user_id)
    changes = data.model_dump(exclude_unset=True)
    if "roles" in changes:
        _check_roles(session, changes["roles"])
        user.roles = sorted(set(changes["roles"]))
    if "name" in changes:
        user.name = changes["name"]
    if "is_active" in changes:
        user.is_active = changes["is_active"]
        if not user.is_active:
            _revoke_all(session, user.id)
    if changes.get("password"):
        user.password_hash = hash_password(changes["password"])
        _revoke_all(session, user.id)
    session.flush()
    audit.record(
        session, actor=actor, action="user.update", entity_type="user", entity_id=user.id,
        inputs={k: ("***" if k == "password" else v) for k, v in changes.items()},
    )
    return user


def login(session: Session, email: str, password: str, ttl_hours: float) -> tuple[str, ApiToken, User]:
    """Check the password and open a session. Raises InvalidCredentials, never says which part was wrong."""
    user = get_user_by_email(session, email)
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        raise InvalidCredentials()
    token = new_token()
    row = ApiToken(
        user_id=user.id, token_hash=token_hash(token),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=ttl_hours),
    )
    session.add(row)
    user.last_login_at = func.now()
    session.flush()
    actor = Actor(id=user.email)
    audit.record(session, actor=actor, action="user.login", entity_type="user", entity_id=user.id)
    return token, row, user


def user_for_token(session: Session, token: str) -> User | None:
    row = session.scalar(
        select(ApiToken).where(
            ApiToken.token_hash == token_hash(token),
            ApiToken.revoked_at.is_(None),
            ApiToken.expires_at > func.now(),
        )
    )
    if row is None:
        return None
    user = session.get(User, row.user_id)
    return user if user and user.is_active else None


def logout(session: Session, token: str) -> None:
    row = session.scalar(select(ApiToken).where(ApiToken.token_hash == token_hash(token)))
    if row is not None and row.revoked_at is None:
        row.revoked_at = func.now()
        session.flush()


def _revoke_all(session: Session, user_id: int) -> None:
    for row in session.scalars(
        select(ApiToken).where(ApiToken.user_id == user_id, ApiToken.revoked_at.is_(None))
    ):
        row.revoked_at = func.now()
