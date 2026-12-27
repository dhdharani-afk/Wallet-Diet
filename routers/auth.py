import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from ..config import FRONTEND_URL, IS_PRODUCTION
from ..database import get_db
from ..models import PasswordResetToken, User
from ..schemas import (
    ForgotPasswordRequest,
    GoogleAuthRequest,
    LoginRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    ResetPasswordRequest,
)
from ..services.auth import (
    SESSION_COOKIE_NAME,
    check_rate_limit,
    clear_user_session,
    create_user_session,
    ensure_user_settings,
    get_current_user,
    hash_password,
    make_initials,
    verify_google_id_token,
    verify_password,
)

router = APIRouter(tags=["auth"])


def _serialize_user(user: User) -> dict:
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "profile_picture": user.profile_picture,
        "auth_provider": user.auth_provider,
        "avatar": user.avatar,
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "last_login": user.last_login.isoformat() if user.last_login else None,
    }


@router.post("/api/auth/register", status_code=201)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else "unknown"
    check_rate_limit(f"register:{client_ip}")

    email = payload.email.lower().strip()
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        if existing.auth_provider == "google":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This email is registered with Google Sign-In. Please continue with Google.",
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        full_name=payload.full_name.strip(),
        email=email,
        hashed_password=hash_password(payload.password),
        auth_provider="email",
        avatar=make_initials(payload.full_name),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    ensure_user_settings(db, user.id)
    _, signed_token = create_user_session(db, user, response, remember_me=False)
    res = {"user": _serialize_user(user)}
    if request.headers.get("x-client-platform") == "mobile":
        res["mobile_token"] = signed_token
    return res


@router.post("/api/auth/login")
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else "unknown"
    email = payload.email.lower().strip()
    check_rate_limit(f"login:{client_ip}:{email}")

    user = db.query(User).filter(User.email == email).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if user.auth_provider == "google" and not user.hashed_password:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This account uses Google Sign-In. Please click 'Continue with Google'.",
        )

    if not user.hashed_password or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    ensure_user_settings(db, user.id)
    _, signed_token = create_user_session(db, user, response, remember_me=payload.remember_me)
    res = {"user": _serialize_user(user)}
    if request.headers.get("x-client-platform") == "mobile":
        res["mobile_token"] = signed_token
    return res


@router.post("/api/auth/google")
def google_login(
    payload: GoogleAuthRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else "unknown"
    check_rate_limit(f"google:{client_ip}")

    ginfo = verify_google_id_token(payload.credential)

    # 1. Lookup by unique Google subject ID
    user = db.query(User).filter(User.google_id == ginfo["google_id"]).first()

    if not user:
        # 2. Prevent unsafe automatic linking with existing password account sharing email
        email_owner = db.query(User).filter(User.email == ginfo["email"]).first()
        if email_owner:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An email/password account already exists for this email address. Please sign in with your password.",
            )

        # 3. First-time Google user
        user = User(
            full_name=ginfo["full_name"],
            email=ginfo["email"],
            google_id=ginfo["google_id"],
            profile_picture=ginfo["profile_picture"],
            auth_provider="google",
            avatar=make_initials(ginfo["full_name"]),
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    else:
        # Refresh profile info from Google on login
        user.full_name = ginfo["full_name"]
        user.profile_picture = ginfo["profile_picture"]
        user.avatar = make_initials(ginfo["full_name"])
        db.commit()
        db.refresh(user)

    ensure_user_settings(db, user.id)
    _, signed_token = create_user_session(db, user, response, remember_me=payload.remember_me)
    res = {"user": _serialize_user(user)}
    if request.headers.get("x-client-platform") == "mobile":
        res["mobile_token"] = signed_token
    return res


@router.post("/api/auth/logout")
def logout(
    response: Response,
    db: Session = Depends(get_db),
    spendwise_session: Optional[str] = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    authorization: Optional[str] = Header(default=None),
):
    bearer_token = (
        authorization.split(" ", 1)[1].strip()
        if authorization and authorization.lower().startswith("bearer ")
        else None
    )
    clear_user_session(db, response, spendwise_session, bearer_token)
    return {"ok": True}


@router.get("/api/auth/me")
def get_me(current_user: User = Depends(get_current_user)):
    return {"user": _serialize_user(current_user)}


@router.post("/api/auth/forgot-password")
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else "unknown"
    check_rate_limit(f"forgot:{client_ip}")

    email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == email).first()

    dev_token = None
    if user and user.auth_provider == "email":
        raw_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        prt = PasswordResetToken(
            user_id=user.id,
            token_hash=token_hash,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
            used=False,
        )
        db.add(prt)
        db.commit()
        if not IS_PRODUCTION:
            print(f"[WalletDiet Password Reset] {email} -> {FRONTEND_URL}?reset_token={raw_token}")
            dev_token = raw_token

    return {
        "ok": True,
        "message": "If an email/password account exists for that address, a reset token has been generated.",
        "dev_reset_token": dev_token,
    }


@router.post("/api/auth/reset-password")
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    token_hash = hashlib.sha256(payload.token.encode("utf-8")).hexdigest()
    prt = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.token_hash == token_hash)
        .first()
    )
    if not prt or prt.used:
        raise HTTPException(status_code=400, detail="Invalid or already used reset token.")

    exp = prt.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Reset token has expired.")

    user = db.query(User).filter(User.id == prt.user_id).first()
    if not user or user.auth_provider != "email":
        raise HTTPException(status_code=400, detail="Account cannot reset password.")

    user.hashed_password = hash_password(payload.new_password)
    prt.used = True
    db.commit()
    return {"ok": True, "message": "Password updated successfully. You can now sign in."}


@router.put("/api/users/profile")
def update_profile(
    payload: ProfileUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()
        if not payload.avatar:
            current_user.avatar = make_initials(current_user.full_name)
    if payload.avatar is not None:
        current_user.avatar = payload.avatar.strip().upper()[:4]

    db.commit()
    db.refresh(current_user)
    return {"user": _serialize_user(current_user)}
