import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from pwdlib import PasswordHash
from pydantic import BaseModel, Field

from db import (
    create_google_user,
    create_local_user,
    delete_user_by_id,
    get_user_by_email,
    get_user_by_google_sub,
    get_user_by_id,
    get_user_counts,
    init_db,
    link_google_to_user,
    list_users,
    serialize_user,
)

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(CURRENT_DIR, ".env"))

# Ephemeral fallback only if JWT_SECRET is missing; production should always set Backend/.env
JWT_SECRET = os.environ.get("JWT_SECRET") or secrets.token_urlsafe(48)
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = int(os.environ.get("JWT_EXPIRE_HOURS", "24"))
COOKIE_NAME = "loomcare_session"
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "false").lower() == "true"

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
password_hasher = PasswordHash.recommended()

router = APIRouter(prefix="/auth", tags=["Authentication"])


def get_google_client_id() -> str:
    return os.environ.get("GOOGLE_CLIENT_ID", "").strip()


def get_admin_emails() -> set[str]:
    raw = os.environ.get("ADMIN_EMAILS", "")
    return {e.strip().lower() for e in raw.split(",") if e.strip()}


def is_admin_email(email: str) -> bool:
    return (email or "").strip().lower() in get_admin_emails()


def serialize_user_with_role(row) -> dict:
    data = serialize_user(row)
    data["is_admin"] = is_admin_email(data["email"])
    return data


class SignupRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=100)
    email: str = Field(..., min_length=5, max_length=254)
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)


class GoogleAuthRequest(BaseModel):
    credential: str = Field(..., min_length=10)


def _normalize_email(email: str) -> str:
    norm = email.strip().lower()
    if not EMAIL_RE.match(norm):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please enter a valid email address.",
        )
    return norm


def _create_access_token(user_id: int, email: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "email": email,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=JWT_EXPIRE_HOURS)).timestamp()),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        max_age=JWT_EXPIRE_HOURS * 3600,
        path="/",
    )


def _extract_token(request: Request) -> Optional[str]:
    cookie_token = request.cookies.get(COOKIE_NAME)
    if cookie_token:
        return cookie_token
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header[7:].strip()
    return None


def get_current_user(request: Request) -> dict:
    token = _extract_token(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in.",
        )
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = int(payload.get("sub"))
    except (jwt.PyJWTError, TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid. Please sign in again.",
        )

    row = get_user_by_id(user_id)
    if not row:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found. Please sign in again.",
        )
    return serialize_user_with_role(row)


def require_admin(current_user: dict = Depends(get_current_user)) -> dict:
    if not current_user.get("is_admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required.",
        )
    return current_user


# Ensure schema exists whenever auth module is imported
init_db()


@router.get("/config")
def auth_config():
    client_id = get_google_client_id()
    return {
        "google_enabled": bool(client_id),
        "google_client_id": client_id if client_id else None,
    }


@router.post("/signup", status_code=status.HTTP_201_CREATED)
def signup(payload: SignupRequest, response: Response):
    full_name = payload.full_name.strip()
    if len(full_name) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please enter your full name.",
        )
    email = _normalize_email(payload.email)
    existing = get_user_by_email(email)
    if existing:
        if existing["auth_provider"] == "google" and not existing["password_hash"]:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This email is already registered with Google Sign-In. Please continue with Google.",
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists. Please sign in instead.",
        )

    pw_hash = password_hasher.hash(payload.password)
    try:
        row = create_local_user(email=email, full_name=full_name, password_hash=pw_hash)
    except Exception as exc:
        if "unique" in str(exc).lower() or "duplicate" in str(exc).lower():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists. Please sign in instead.",
            )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not create account right now. Please try again.",
        )
    token = _create_access_token(row["id"], row["email"])
    _set_session_cookie(response, token)
    return {
        "user": serialize_user_with_role(row),
        "access_token": token,
        "message": "Account created successfully.",
    }


@router.post("/login")
def login(payload: LoginRequest, response: Response):
    email = _normalize_email(payload.email)
    row = get_user_by_email(email)
    if not row:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not row["password_hash"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This account uses Google Sign-In. Please click Continue with Google.",
        )
    if not password_hasher.verify(payload.password, row["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    token = _create_access_token(row["id"], row["email"])
    _set_session_cookie(response, token)
    return {
        "user": serialize_user_with_role(row),
        "access_token": token,
        "message": "Signed in successfully.",
    }


@router.post("/google")
def google_auth(payload: GoogleAuthRequest, response: Response):
    client_id = get_google_client_id()
    if not client_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google Sign-In is not configured yet. Add GOOGLE_CLIENT_ID to Backend/.env.",
        )

    try:
        id_info = google_id_token.verify_oauth2_token(
            payload.credential,
            google_requests.Request(),
            client_id,
        )
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google credential. Please try again.",
        )

    if not id_info.get("email_verified"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your Google email address must be verified to sign in.",
        )

    google_sub = id_info.get("sub")
    email = (id_info.get("email") or "").strip().lower()
    full_name = (id_info.get("name") or email.split("@")[0]).strip()
    avatar_url = id_info.get("picture")

    if not google_sub or not email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Incomplete Google profile data received.",
        )

    row = get_user_by_google_sub(google_sub)
    if not row:
        existing_by_email = get_user_by_email(email)
        if existing_by_email:
            row = link_google_to_user(
                user_id=existing_by_email["id"],
                google_sub=google_sub,
                avatar_url=avatar_url,
                full_name=full_name,
            )
        else:
            row = create_google_user(
                email=email,
                full_name=full_name,
                google_sub=google_sub,
                avatar_url=avatar_url,
            )

    token = _create_access_token(row["id"], row["email"])
    _set_session_cookie(response, token)
    return {
        "user": serialize_user_with_role(row),
        "access_token": token,
        "message": "Signed in with Google.",
    }


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(key=COOKIE_NAME, path="/", samesite="lax")
    return {"message": "Signed out."}


@router.get("/me")
def me(current_user: dict = Depends(get_current_user)):
    return {"user": current_user}


@router.get("/admin/users")
def admin_list_users(q: str = "", admin: dict = Depends(require_admin)):
    users = list_users(q)
    for u in users:
        u["is_admin"] = is_admin_email(u["email"])
    return {
        "summary": get_user_counts(),
        "users": users,
    }


@router.delete("/admin/users/{user_id}")
def admin_delete_user(user_id: int, admin: dict = Depends(require_admin)):
    if user_id == admin["id"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot delete your own currently signed-in admin account.",
        )
    target = get_user_by_id(user_id)
    if not target:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User account not found.",
        )
    delete_user_by_id(user_id)
    return {
        "message": f"Deleted account {target['email']}.",
        "deleted_id": user_id,
        "summary": get_user_counts(),
    }
