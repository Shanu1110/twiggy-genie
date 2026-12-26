"""Opaque, revocable bearer sessions. Evaluation accounts have no login credentials."""
from collections import defaultdict, deque
from contextlib import contextmanager
import hashlib
import os
import secrets
import threading
import time
from typing import Literal
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .database import conversations, invitations, orders, previews, sessions, users

router = APIRouter(prefix="/api")
hasher = PasswordHasher()
dummy = hasher.hash(secrets.token_urlsafe())
bearer = HTTPBearer(auto_error=False)
_rate_lock = threading.Lock()
_hits = defaultdict(deque)
_last_prune = 0.0
_last_cleanup = 0.0
_MAX_RATE_KEYS = 10_000


def _trust_cf_header() -> bool:
    return os.getenv("TRUST_CF_HEADER", "").strip().lower() in ("1", "true", "yes")


def client_ip(request: Request) -> str:
    # Trust CF-Connecting-IP only when explicitly deployed behind Cloudflare.
    if _trust_cf_header():
        cf = request.headers.get("cf-connecting-ip", "").strip()
        if cf:
            return cf
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def _prune_hits(now: float, window: int):
    expired = [k for k, q in _hits.items() if not q or now - q[-1] >= window]
    for k in expired:
        _hits.pop(k, None)
    if len(_hits) >= _MAX_RATE_KEYS:
        oldest = sorted(_hits.items(), key=lambda item: item[1][-1] if item[1] else 0.0)
        for k, _ in oldest[: len(_hits) - _MAX_RATE_KEYS + 1]:
            _hits.pop(k, None)


def check_key_rate_limit(key: tuple, limit: int, window: int = 60):
    global _last_prune
    now = time.monotonic()
    with _rate_lock:
        if now - _last_prune >= window or len(_hits) >= _MAX_RATE_KEYS:
            _prune_hits(now, window)
            _last_prune = now
        q = _hits[key]
        while q and now - q[0] >= window:
            q.popleft()
        if len(q) >= limit:
            retry_after = max(1, int(window - (now - q[0])))
            raise HTTPException(429, "Too many requests. Please retry shortly.",
                                headers={"Retry-After": str(retry_after)})
        q.append(now)


def check_rate_limit(request: Request, bucket: str, limit: int, window: int = 60):
    check_key_rate_limit((bucket, client_ip(request)), limit, window)


def cleanup_expired(conn, now=None):
    cutoff = int(time.time()) if now is None else now
    removed_sessions = conn.execute(sessions.delete().where(sessions.c.expires <= cutoff)).rowcount
    removed_previews = conn.execute(previews.delete().where(previews.c.expires <= cutoff)).rowcount
    removed_invites = conn.execute(invitations.delete().where(invitations.c.expires <= cutoff)).rowcount
    active_uids = select(sessions.c.user_id)
    order_uids = select(orders.c.user_id)
    stale_anon = select(users.c.id).where(
        users.c.email.is_(None),
        ~users.c.id.in_(active_uids),
        ~users.c.id.in_(order_uids),
    )
    stale_ids = list(conn.scalars(stale_anon).all())
    if stale_ids:
        conn.execute(conversations.delete().where(conversations.c.user_id.in_(stale_ids)))
        conn.execute(previews.delete().where(previews.c.user_id.in_(stale_ids)))
        conn.execute(invitations.delete().where(invitations.c.user_id.in_(stale_ids)))
        conn.execute(users.delete().where(users.c.id.in_(stale_ids)))
    return {"sessions": removed_sessions, "previews": removed_previews,
            "invitations": removed_invites, "anonymous_users": len(stale_ids)}
CENTRES = {
    "Bengaluru": (12.968, 77.587), "Mumbai": (19.059, 72.878),
    "Delhi": (28.622, 77.215), "Chennai": (13.069, 80.275),
    "Hyderabad": (17.389, 78.480), "Pune": (18.512, 73.874),
}
Allergen = Literal["peanut", "tree_nut", "gluten", "dairy", "egg", "soy", "shellfish"]
Diet = Literal["veg", "jain", "eggetarian", "nonveg"]


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Profile(Inputs):
    diet: Diet
    allergens: list[Allergen] = Field(default_factory=list, max_length=7)
    city: str
    budget: int = Field(default=500, gt=0, le=100000, strict=True)
    address: str = Field(default="City centre", min_length=1, max_length=250)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)

    @field_validator("city")
    @classmethod
    def supported(cls, city):
        name = city.strip().title()
        if name == "Bangalore":
            name = "Bengaluru"
        if name not in CENTRES:
            raise ValueError("Unsupported delivery city")
        return name

    @model_validator(mode="after")
    def address_location(self):
        if not self.address.strip() or (self.lat is None) != (self.lng is None):
            raise ValueError("Supply an address and either both coordinates or neither")
        return self


class Credentials(Inputs):
    email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=10, max_length=128)


class Signup(Credentials):
    profile: Profile


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def issue(conn, uid, lifetime=86400):
    token = secrets.token_urlsafe(32)
    conn.execute(sessions.insert().values(digest=digest(token), user_id=uid,
                                         expires=int(time.time()) + lifetime))
    return {"token": token}


def _run_background_cleanup(db):
    try:
        with db.begin() as conn:
            cleanup_expired(conn)
    except Exception:
        pass


def create_user(db, profile, credentials=None):
    global _last_cleanup
    uid = uuid4().hex
    values = {"id": uid, "profile": profile.model_dump()}
    if credentials:
        values.update(email=credentials.email.lower(),
                      password_hash=hasher.hash(credentials.password))
    should_cleanup = False
    with _rate_lock:
        now = time.monotonic()
        if now - _last_cleanup >= 900:
            _last_cleanup = now
            should_cleanup = True
    try:
        with db.begin() as conn:
            conn.execute(users.insert().values(**values))
            result = issue(conn, uid, 86400 if credentials else 7200)
    except IntegrityError:
        raise HTTPException(409, "Account already exists") from None
    if should_cleanup:
        threading.Thread(target=_run_background_cleanup, args=(db,), daemon=True).start()
    return result


@router.post("/eval/token")
def evaluate(profile: Profile, request: Request):
    check_rate_limit(request, "eval_token", int(os.getenv("EVAL_RATE_LIMIT", "300")))
    return create_user(request.app.state.db, profile)


@router.post("/auth/signup", status_code=201)
def signup(body: Signup, request: Request):
    check_rate_limit(request, "auth_signup", int(os.getenv("AUTH_RATE_LIMIT", "60")))
    return create_user(request.app.state.db, body.profile, body)


@router.post("/auth/login")
def login(body: Credentials, request: Request):
    check_rate_limit(request, "auth_login", int(os.getenv("AUTH_RATE_LIMIT", "60")))
    with request.app.state.db.begin() as conn:
        row = conn.execute(select(users).where(users.c.email == body.email.lower())).first()
        try:
            hasher.verify(row.password_hash if row else dummy, body.password)
        except VerifyMismatchError:
            raise HTTPException(401, "Invalid credentials") from None
        if not row:
            raise HTTPException(401, "Invalid credentials")
        return issue(conn, row.id)


@contextmanager
def transaction(db, key, write):
    with db.begin() as conn:
        if write and conn.dialect.name == "sqlite":
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        query = select(users).join(sessions).where(
            sessions.c.digest == key, sessions.c.expires > int(time.time()))
        if write:
            query = query.with_for_update()
        user = conn.execute(query).first()
        if user is None:
            raise HTTPException(401, "Missing, expired or revoked session",
                                headers={"WWW-Authenticate": "Bearer"})
        yield conn, user, key


def account(request: Request, auth: HTTPAuthorizationCredentials | None = Depends(bearer)):
    key = digest(auth.credentials) if auth else None
    with transaction(request.app.state.db, key, request.method != "GET") as ctx:
        yield ctx


@router.post("/auth/logout")
def logout(ctx=Depends(account, scope="function")):
    conn, user, key = ctx
    conn.execute(invitations.delete().where(invitations.c.user_id == user.id))
    conn.execute(sessions.delete().where(sessions.c.digest == key))
    return {"logged_out": True}


@router.get("/profile")
def profile(ctx=Depends(account, scope="function")):
    return ctx[1].profile


def change(conn, user, **values):
    if "cart" in values and not values["cart"]:
        conn.execute(invitations.delete().where(invitations.c.user_id == user.id))
    conn.execute(users.update().where(users.c.id == user.id).values(
        version=user.version + 1, **values))
    conn.execute(previews.delete().where(previews.c.user_id == user.id))


@router.put("/profile")
def replace_profile(body: Profile, ctx=Depends(account, scope="function")):
    conn, user, _ = ctx
    if body.model_dump() != user.profile:
        change(conn, user, profile=body.model_dump(), cart={})
    return body
