"""Auth/debug-маршруты."""

from __future__ import annotations

import asyncio

from dds_core.application.timeout_guard import run_with_timeout
from fastapi import APIRouter, HTTPException

from ..auth import AdminSessionDep, AuthDep
from ..context import AuthActionDepsDep, require_event_bus
from ..schemas.auth import ChangePasswordRequest, ChangePasswordResponse, DebugEvent

router = APIRouter()


@router.post("/debug/filter-events")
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
    *,
    auth: AuthDep,
    deps: AuthActionDepsDep,
) -> ChangePasswordResponse:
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
        raise HTTPException(
            status_code=504,
            detail="Сервер перегружен. Попробуйте позже.",
        ) from None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ChangePasswordResponse(message="Пароль изменён.")
