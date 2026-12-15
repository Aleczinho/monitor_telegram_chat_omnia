"""Dashboard Web (read-only views over the event queue)."""

from app.dashboard.routes import api_router, router

__all__ = ["router", "api_router"]
