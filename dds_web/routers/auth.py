"""Auth/debug-маршруты."""

from __future__ import annotations

import asyncio

from dds_core.application.timeout_guard import run_with_timeout
from fastapi import APIRouter, Request

from ..api_errors import ApiError
from ..auth import AdminSessionDep, AuthDep, SessionDep, extract_token
from ..context import AuthActionDepsDep, require_event_bus
from ..schemas.auth import (
    ChangePasswordRequest,
    ChangePasswordResponse,
    DebugEvent,
    DebugFilterResponse,
)
from ..security import client_ip

router = APIRouter()


@router.post("/debug/filter-events", response_model=DebugFilterResponse)
async def debug_filter_events(event: DebugEvent, session: AdminSessionDep) -> dict[str, str]:
    _ = session
    print(
        f"[DEBUG FILTER] type={event.event_type} "
        f"category={event.category or '-'} "
        f"value={event.value or '-'} "
        f"details={event.details or {}}"
    )
    return {"status": "ok"}


@router.post("/auth/change-password", response_model=ChangePasswordResponse)
async def change_password(
    request_body: ChangePasswordRequest,
    request: Request,
    *,
    session: SessionDep,
    auth: AuthDep,
    deps: AuthActionDepsDep,
) -> ChangePasswordResponse:
    if request_body.username != session.username:
        raise ApiError(status_code=403, detail="Можно менять только свой пароль.")

    limiter = getattr(request.app.state, "login_rate_limiter", None)
    limiter_key = f"change-password:{client_ip(request)}:{session.username}"
    if limiter is not None and not limiter.allowed(limiter_key):
        raise ApiError(status_code=429, detail="Слишком много попыток. Попробуйте позже.")

    event_bus = require_event_bus(deps)
    loop = asyncio.get_running_loop()
    try:
        await run_with_timeout(
            loop.run_in_executor(
                deps.api_executor,
                auth.change_password,
                request_body.username,
                request_body.old_password,
                request_body.new_password,
            ),
            operation="auth.login",
            event_bus=event_bus,
            context=request_body.username,
            recovery_action="Смена пароля прервана по таймауту.",
        )
    except TimeoutError:
        raise ApiError(
            status_code=504,
            detail="Сервер перегружен. Попробуйте позже.",
        ) from None
    except ValueError as exc:
        if limiter is not None:
            limiter.record_failure(limiter_key)
        message = str(exc)
        if "не найден" in message or "текущий пароль" in message:
            message = "Неверный логин или пароль."
        raise ApiError(status_code=400, detail=message) from exc
    if limiter is not None:
        limiter.reset(limiter_key)
    token = extract_token(request)
    auth.revoke_sessions_for_user(session.username, except_token=token)
    return ChangePasswordResponse(message="Пароль изменён.")
