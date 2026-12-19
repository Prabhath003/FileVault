from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status

from filevault.api.deps import AuthSvc, CurrentUser, IPDep, SessionDep, auth_rate_limit
from filevault.schemas import (
    ChangePasswordRequest,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenPair,
    UserOut,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(auth_rate_limit)],
)
def register(body: RegisterRequest, session: SessionDep, svc: AuthSvc, ip: IPDep) -> UserOut:
    """Create an account. The first account created becomes the administrator."""
    return UserOut.model_validate(svc.register(session, body.email, body.password, ip))


@router.post("/login", response_model=TokenPair, dependencies=[Depends(auth_rate_limit)])
def login(body: LoginRequest, session: SessionDep, svc: AuthSvc, ip: IPDep) -> TokenPair:
    return svc.login(session, body.email, body.password, ip)


@router.post("/refresh", response_model=TokenPair, dependencies=[Depends(auth_rate_limit)])
def refresh(body: RefreshRequest, session: SessionDep, svc: AuthSvc, ip: IPDep) -> TokenPair:
    """Exchange a refresh token for a new pair. Refresh tokens are single use."""
    return svc.refresh(session, body.refresh_token, ip)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(body: RefreshRequest, session: SessionDep, svc: AuthSvc) -> Response:
    svc.logout(session, body.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    body: ChangePasswordRequest, user: CurrentUser, session: SessionDep, svc: AuthSvc, ip: IPDep
) -> Response:
    svc.change_password(session, user, body.current_password, body.new_password, ip)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
