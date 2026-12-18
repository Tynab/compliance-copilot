import logging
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
    LOGIN_RATE_LIMIT,
    LOGIN_RATE_WINDOW_SECONDS,
)
from .database import AppUser, Organization, PolicyDocument, SessionLocal
from .rag import ingest_text
from .schemas import RegisterRequest, UserView
from .security import hash_password, verify_password
from .seed import POLICIES

logger = logging.getLogger(__name__)
JWT_ALGORITHM = "HS256"
# Used when the email is unknown, so both cases cost one bcrypt check.
_DUMMY_HASH = hash_password(uuid.uuid4().hex)


class LoginRateLimiter:
    """Small in-process limiter. Behind several replicas, add a shared limiter at the proxy."""

    def __init__(self, limit: int, window_seconds: int) -> None:
        self.limit = limit
        self.window = window_seconds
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

    def check(self, key: str) -> None:
        if self.limit <= 0:
            return
        with self._lock:
            if len(self._prune(key, time.monotonic())) >= self.limit:
                raise HTTPException(429, "Đăng nhập sai quá nhiều lần. Vui lòng thử lại sau ít phút.")

    def record_failure(self, key: str) -> None:
        with self._lock:
            now = time.monotonic()
            self._prune(key, now)
            self._attempts.setdefault(key, deque()).append(now)
            # Keep memory bounded if someone sprays many addresses.
            if len(self._attempts) > 10_000:
                for stale in [k for k, v in self._attempts.items() if not v or v[-1] <= now - self.window]:
                    self._attempts.pop(stale, None)

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._attempts.clear()
            else:
                self._attempts.pop(key, None)


login_limiter = LoginRateLimiter(LOGIN_RATE_LIMIT, LOGIN_RATE_WINDOW_SECONDS)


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
    limiter_key = f"{client_key}|{email}"
    login_limiter.check(limiter_key)
    with SessionLocal() as session:
        user = session.scalar(select(AppUser).where(AppUser.email == email))
    password_ok = verify_password(password, user.password_hash if user else _DUMMY_HASH)
    if not user or not password_ok:
        login_limiter.record_failure(limiter_key)
        raise HTTPException(401, "Email hoặc mật khẩu không đúng")
    login_limiter.reset(limiter_key)
    return issue_token(user.id), to_view(user)


def register_account(payload: RegisterRequest) -> tuple[str, UserView]:
    if not ALLOW_REGISTRATION:
        raise HTTPException(403, "Tự đăng ký đang tắt. Liên hệ quản trị viên để được cấp tài khoản.")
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
    with SessionLocal() as session:
        if session.scalar(select(AppUser.id).where(AppUser.email == payload.email)):
            raise HTTPException(409, "Email đã được sử dụng")
        session.add(Organization(id=organization_id, name=payload.organization_name))
        session.add(user)
        session.add_all(
            [
                PolicyDocument(
                    id=f"{organization_id}-{item['id']}",
                    organization_id=organization_id,
                    title=item["title"],
                    category=item["category"],
                    classification=item["classification"],
                    allowed_departments=item["allowed_departments"],
                    allowed_roles=item["allowed_roles"],
                    content=item["content"],
                )
                for item in POLICIES
            ]
        )
        try:
            session.commit()
        except IntegrityError as error:
            session.rollback()
            raise HTTPException(409, "Email đã được sử dụng") from error
    user_view = to_view(user)
    # The account exists now. A starter policy that fails to index is marked failed in the
    # document list instead of failing the whole sign-up.
    for policy in POLICIES:
        try:
            ingest_text(
                user_view,
                policy["title"],
                policy["content"],
                policy["classification"],
                policy["allowed_departments"],
                policy["allowed_roles"],
                source_type="policy",
            )
        except Exception:
            logger.exception("Could not index starter policy %s for %s", policy["id"], organization_id)
    return issue_token(user.id), user_view


def current_user(token: str | None) -> UserView:
    if not token:
        raise HTTPException(401, "Cần đăng nhập")
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM], options={"require": ["exp", "sub"]})
    except jwt.ExpiredSignatureError as error:
        raise HTTPException(401, "Phiên đăng nhập đã hết hạn") from error
    except jwt.PyJWTError as error:
        raise HTTPException(401, "Token không hợp lệ") from error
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
