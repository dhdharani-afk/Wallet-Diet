import hashlib
import secrets
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Cookie, Depends, Header, HTTPException, Request, Response, status
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from itsdangerous import BadSignature, URLSafeSerializer
from sqlalchemy.orm import Session

from ..config import GOOGLE_ANDROID_CLIENT_ID, GOOGLE_CLIENT_ID, IS_PRODUCTION, SESSION_SECRET
from ..database import get_db
from ..models import AppSettings, User, UserSession

ph = PasswordHasher()
_serializer = URLSafeSerializer(SESSION_SECRET, salt="spendwise-session")

SESSION_COOKIE_NAME = "spendwise_session"
CSRF_COOKIE_NAME = "spendwise_csrf"

# In-memory sliding-window rate limiter for auth endpoints
_RATE_BUCKETS: Dict[str, list[float]] = defaultdict(list)


def check_rate_limit(key: str, max_attempts: int = 12, window_seconds: int = 300) -> None:
    now = time.time()
    cutoff = now - window_seconds
    bucket = [t for t in _RATE_BUCKETS[key] if t > cutoff]
    if len(bucket) >= max_attempts:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many authentication attempts. Please wait a few minutes and try again.",
        )
    bucket.append(now)
    _RATE_BUCKETS[key] = bucket


def hash_password(password: str) -> str:
    return ph.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return ph.verify(hashed, password)
    except VerifyMismatchError:
        return False


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def make_initials(full_name: str) -> str:
    parts = [p for p in full_name.strip().split() if p]
    if not parts:
        return "U"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def ensure_user_settings(db: Session, user_id: int) -> AppSettings:
    cfg = db.query(AppSettings).filter(AppSettings.user_id == user_id).first()
    if not cfg:
        cfg = AppSettings(user_id=user_id, currency="INR", theme="dark", hide_amounts=False)
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return cfg


def create_user_session(
    db: Session, user: User, response: Response, remember_me: bool = False
) -> tuple[str, str]:
    raw_token = secrets.token_urlsafe(32)
    ttl = timedelta(days=30) if remember_me else timedelta(hours=24)
    expires_at = datetime.now(timezone.utc) + ttl

    session_row = UserSession(
        user_id=user.id,
        token_hash=_hash_token(raw_token),
        remember_me=remember_me,
        expires_at=expires_at,
    )
    db.add(session_row)
    user.last_login = datetime.now(timezone.utc)
    db.commit()

    signed_cookie = _serializer.dumps({"t": raw_token, "u": user.id})
    csrf_token = secrets.token_urlsafe(24)
    max_age = int(ttl.total_seconds())

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=signed_cookie,
        httponly=True,
        samesite="lax",
        secure=IS_PRODUCTION,
        max_age=max_age,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        samesite="lax",
        secure=IS_PRODUCTION,
        max_age=max_age,
        path="/",
    )
    return csrf_token, signed_cookie


def clear_user_session(
    db: Session,
    response: Response,
    session_cookie: Optional[str],
    bearer_token: Optional[str] = None,
) -> None:
    for tok in (session_cookie, bearer_token):
        if tok:
            try:
                payload = _serializer.loads(tok)
                raw_token = payload.get("t")
                if raw_token:
                    db.query(UserSession).filter(
                        UserSession.token_hash == _hash_token(raw_token)
                    ).delete()
                    db.commit()
            except BadSignature:
                pass

    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    response.delete_cookie(key=CSRF_COOKIE_NAME, path="/")


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
    spendwise_session: Optional[str] = Cookie(default=None),
    spendwise_csrf: Optional[str] = Cookie(default=None),
    x_csrf_token: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
) -> User:
    bearer_token = None
    if authorization and authorization.lower().startswith("bearer "):
        bearer_token = authorization.split(" ", 1)[1].strip()

    token_to_verify = spendwise_session or bearer_token
    if not token_to_verify:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )

    try:
        payload = _serializer.loads(token_to_verify)
        raw_token = payload.get("t")
        user_id = payload.get("u")
    except BadSignature:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid session",
        )

    if not raw_token or not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid session",
        )

    # CSRF check on cookie-authenticated state-changing requests (web)
    if spendwise_session and not bearer_token and request.method in ("POST", "PUT", "PATCH", "DELETE"):
        if not spendwise_csrf or not x_csrf_token or not secrets.compare_digest(spendwise_csrf, x_csrf_token):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="CSRF validation failed",
            )

    session_row = (
        db.query(UserSession)
        .filter(UserSession.token_hash == _hash_token(raw_token))
        .first()
    )
    if not session_row:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or logged out",
        )

    expires_at = session_row.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < datetime.now(timezone.utc):
        db.delete(session_row)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired",
        )

    user = db.query(User).filter(User.id == session_row.user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )
    return user


def verify_google_id_token(credential: str) -> dict:
    valid_audiences = [a for a in (GOOGLE_CLIENT_ID, GOOGLE_ANDROID_CLIENT_ID) if a]
    if not valid_audiences:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google Sign-In is not configured on the server (missing GOOGLE_CLIENT_ID).",
        )
    try:
        idinfo = google_id_token.verify_oauth2_token(
            credential,
            google_requests.Request(),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid Google credential: {exc}",
        )

    if idinfo.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        raise HTTPException(status_code=401, detail="Invalid Google token issuer")
    if idinfo.get("aud") not in valid_audiences:
        raise HTTPException(status_code=401, detail="Google token audience mismatch")
    if not idinfo.get("email_verified"):
        raise HTTPException(status_code=401, detail="Google email address is not verified")

    return {
        "google_id": idinfo["sub"],
        "email": idinfo["email"].lower().strip(),
        "full_name": idinfo.get("name") or idinfo["email"].split("@")[0],
        "profile_picture": idinfo.get("picture"),
    }
