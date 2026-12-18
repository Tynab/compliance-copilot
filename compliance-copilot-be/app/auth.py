import threading
import time
import uuid
from collections import deque
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .config import (
    ALLOW_REGISTRATION,
    JWT_EXPIRE_MINUTES,
    JWT_SECRET,
    LOGIN_IP_RATE_LIMIT,
    LOGIN_RATE_LIMIT,
    LOGIN_RATE_WINDOW_SECONDS,
    REGISTER_RATE_LIMIT,
    REGISTER_RATE_WINDOW_SECONDS,
)
from .database import AppUser, KnowledgeDocument, Organization, PolicyDocument, SessionLocal
from .schemas import RegisterRequest, UserView
from .security import hash_password, verify_password
from .seed import POLICIES

JWT_ALGORITHM = "HS256"
EMAIL_TAKEN = "Email đã được sử dụng"
# Used when the email is unknown, so both cases cost one bcrypt check.
_DUMMY_HASH = hash_password(uuid.uuid4().hex)


class RateLimiter:
    """Small in-process sliding-window limiter. Behind several replicas, add a shared one at the proxy.

    `hit` checks and records in one step under the lock, so parallel requests cannot all slip
    under the limit before any of them is counted.
    """

    def __init__(self, limit: int, window_seconds: int, message: str) -> None:
        self.limit = limit
        self.window = window_seconds
        self.message = message
        self._attempts: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        attempts = self._attempts.get(key, deque())
        while attempts and attempts[0] <= now - self.window:
            attempts.popleft()
        if attempts:
            self._attempts[key] = attempts
        else:
            self._attempts.pop(key, None)
        return attempts

    def hit(self, key: str) -> None:
        if self.limit <= 0:
            return
        with self._lock:
            now = time.monotonic()
            if len(self._prune(key, now)) >= self.limit:
                raise HTTPException(429, self.message)
            self._attempts.setdefault(key, deque()).append(now)
            # Keep memory bounded if someone sprays many keys.
            if len(self._attempts) > 10_000:
                for stale in [k for k, v in self._attempts.items() if not v or v[-1] <= now - self.window]:
                    self._attempts.pop(stale, None)

    def release(self, key: str) -> None:
        """Gives back the most recent hit, for an attempt that turned out fine."""
        with self._lock:
            attempts = self._attempts.get(key)
            if attempts:
                attempts.pop()
                if not attempts:
                    self._attempts.pop(key, None)

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._attempts.clear()
            else:
                self._attempts.pop(key, None)


TOO_MANY_LOGINS = "Đăng nhập sai quá nhiều lần. Vui lòng thử lại sau ít phút."
# Failed attempts for one email from one address.
login_limiter = RateLimiter(LOGIN_RATE_LIMIT, LOGIN_RATE_WINDOW_SECONDS, TOO_MANY_LOGINS)
# Failed attempts from one address across every email (password spraying).
login_ip_limiter = RateLimiter(LOGIN_IP_RATE_LIMIT, LOGIN_RATE_WINDOW_SECONDS, TOO_MANY_LOGINS)
register_limiter = RateLimiter(
    REGISTER_RATE_LIMIT,
    REGISTER_RATE_WINDOW_SECONDS,
    "Đã tạo quá nhiều tài khoản từ địa chỉ này. Vui lòng thử lại sau.",
)


def reset_rate_limits() -> None:
    for limiter in (login_limiter, login_ip_limiter, register_limiter):
        limiter.reset()


def to_view(user: AppUser) -> UserView:
    return UserView(
        id=user.id,
        name=user.name,
        email=user.email,
        organization_id=user.organization_id,
        department=user.department,
        roles=list(user.roles or []),
    )


def issue_token(user_id: str) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {"sub": user_id, "iat": now, "exp": now + timedelta(minutes=JWT_EXPIRE_MINUTES)},
        JWT_SECRET,
        algorithm=JWT_ALGORITHM,
    )


def login_with_password(email: str, password: str, client_key: str = "") -> tuple[str, UserView]:
    email_key, ip_key = f"{client_key}|{email}", f"ip|{client_key}"
    # Count the attempt before checking the password; a successful login gives it back.
    login_limiter.hit(email_key)
    try:
        login_ip_limiter.hit(ip_key)
    except HTTPException:
        login_limiter.release(email_key)
        raise
    with SessionLocal() as session:
        user = session.scalar(select(AppUser).where(AppUser.email == email))
    password_ok = verify_password(password, user.password_hash if user else _DUMMY_HASH)
    if not user or not password_ok:
        raise HTTPException(401, "Email hoặc mật khẩu không đúng")
    login_limiter.reset(email_key)
    login_ip_limiter.release(ip_key)
    return issue_token(user.id), to_view(user)


def register_account(payload: RegisterRequest, client_key: str = "") -> tuple[str, UserView, list[str]]:
    """Creates an organization with its first admin. Returns the token, the user and the ids of
    the starter policies, which the caller indexes in the background so sign-up stays fast."""
    if not ALLOW_REGISTRATION:
        raise HTTPException(403, "Tự đăng ký đang tắt. Liên hệ quản trị viên để được cấp tài khoản.")
    register_limiter.hit(client_key)
    organization_id = f"org-{uuid.uuid4().hex[:12]}"
    user = AppUser(
        id=f"usr-{uuid.uuid4().hex[:12]}",
        organization_id=organization_id,
        name=payload.name,
        email=payload.email,
        department="operations",
        roles=["requester", "workspace_admin"],
        password_hash=hash_password(payload.password),
    )
    now = datetime.now(UTC)
    documents: list[KnowledgeDocument] = []
    with SessionLocal() as session:
        if session.scalar(select(AppUser.id).where(AppUser.email == payload.email)):
            raise HTTPException(409, EMAIL_TAKEN)
        session.add(Organization(id=organization_id, name=payload.organization_name))
        session.add(user)
        for item in POLICIES:
            policy_id = f"{organization_id}-{item['id']}"
            session.add(
                PolicyDocument(
                    id=policy_id,
                    organization_id=organization_id,
                    title=item["title"],
                    category=item["category"],
                    classification=item["classification"],
                    allowed_departments=item["allowed_departments"],
                    allowed_roles=item["allowed_roles"],
                    content=item["content"],
                )
            )
            document = KnowledgeDocument(
                id=f"knowledge-{policy_id}",
                organization_id=organization_id,
                title=item["title"],
                source_type="policy",
                classification=item["classification"],
                allowed_departments=item["allowed_departments"],
                allowed_roles=item["allowed_roles"],
                created_by=user.id,
                created_at=now,
            )
            document.set_status("uploaded", "Chính sách mẫu, đang chờ lập chỉ mục.")
            documents.append(document)
        session.add_all(documents)
        try:
            session.commit()
        except IntegrityError as error:
            session.rollback()
            raise HTTPException(409, EMAIL_TAKEN) from error
    return issue_token(user.id), to_view(user), [document.id for document in documents]


def decode_token(token: str | None) -> dict:
    """Checks the signature and expiry only; no database call, so it is cheap enough to run
    before a request body is read."""
    if not token:
        raise HTTPException(401, "Cần đăng nhập")
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM], options={"require": ["exp", "sub"]})
    except jwt.ExpiredSignatureError as error:
        raise HTTPException(401, "Phiên đăng nhập đã hết hạn") from error
    except jwt.PyJWTError as error:
        raise HTTPException(401, "Token không hợp lệ") from error


def current_user(token: str | None) -> UserView:
    payload = decode_token(token)
    with SessionLocal() as session:
        user = session.get(AppUser, payload["sub"])
    if not user:
        raise HTTPException(401, "User không tồn tại")
    return to_view(user)


def bearer_token(authorization: str | None) -> str | None:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() == "bearer" and token.strip():
        return token.strip()
    return None


def user_from_request(authorization: str | None, body_token: str | None = None) -> UserView:
    """Prefer the Authorization header; accept the legacy body/form token as a fallback."""
    return current_user(bearer_token(authorization) or body_token)


def require_admin(user: UserView, message: str = "Chỉ workspace admin được thực hiện thao tác này") -> None:
    if "workspace_admin" not in user.roles:
        raise HTTPException(403, message)
