"""Modular FastAPI APIRouters for AetherStack Workbench."""
from .platform import router as platform_router
from .publishing import router as publishing_router
from .shadow import router as shadow_router

__all__ = ["platform_router", "publishing_router", "shadow_router"]
