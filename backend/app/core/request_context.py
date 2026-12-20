from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass
from typing import Optional


@dataclass
class RequestContext:
    actor_id: Optional[int] = None
    actor_name: str = "system"
    actor_ip: Optional[str] = None
    request_method: Optional[str] = None
    request_path: Optional[str] = None


_current_ctx: ContextVar[Optional[RequestContext]] = ContextVar("request_context", default=None)


def get_request_context() -> RequestContext:
    ctx = _current_ctx.get()
    if ctx is None:
        return RequestContext()
    return ctx


def set_request_context(ctx: RequestContext):
    return _current_ctx.set(ctx)


def reset_request_context(token) -> None:
    _current_ctx.reset(token)
