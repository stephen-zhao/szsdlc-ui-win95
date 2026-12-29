"""The services layer: what the viewer does, as plain Python, for any interface.

Framework-free: nothing here imports FastAPI, Starlette, uvicorn or pydantic,
or anything in `szsdlc_ui_win95.web`; a test holds that line (see AGENTS.md,
"Layers"). Dependencies arrive through constructors, never a framework's
injection.
"""

from .assist import Assistant, AssistService, Brief, Feature, ProposalTool, Turn
from .errors import Conflict, Forbidden, Invalid, NotFound, Rejected, ServiceError, Stale, Unavailable
from .refine import Refine
from .viewer import Raw, ViewerService

#: Every agentic action (✦) the viewer has.
FEATURES: tuple[Feature, ...] = (Refine(),)

__all__ = ["ServiceError", "NotFound", "Forbidden", "Invalid", "Conflict", "Stale", "Rejected", "Unavailable", "Raw",
           "ViewerService", "Assistant", "AssistService", "Brief", "FEATURES", "Feature", "ProposalTool", "Turn"]
