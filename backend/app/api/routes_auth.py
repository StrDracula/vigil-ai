"""Authentication endpoints for obtaining and inspecting Bearer tokens."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.core.auth import AuthenticatedUser, get_auth_manager, require_authenticated

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=128)
    password: str = Field(..., min_length=1, max_length=256)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    username: str
    role: str


@router.post("/login", response_model=LoginResponse)
async def login(payload: LoginRequest, request: Request):
    """Authenticate username/password and issue an HMAC-SHA256 bearer token."""
    manager = get_auth_manager(request)
    user = manager.authenticate(payload.username, payload.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = manager.issue_token(user)
    return LoginResponse(
        access_token=token,
        expires_in=manager.settings.auth_token_ttl_seconds,
        username=user.username,
        role=user.role.value,
    )


@router.get("/me")
async def get_current_user(user: AuthenticatedUser = Depends(require_authenticated)):
    """Return the authenticated caller's username and role."""
    return {"username": user.username, "role": user.role.value}
