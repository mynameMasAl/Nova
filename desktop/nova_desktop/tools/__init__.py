"""Tool registry builder wiring all Nova desktop integrations."""

from __future__ import annotations

from typing import Any, Callable, Optional

from ..agent.llm import LLMRouter
from ..config import NovaSettings
from ..db.repositories import NovaRepository
from ..system.desktop_controller import DesktopController
from ..system.permissions import PermissionStore
from .base import ToolRegistry
from .browser_tool import (
    BrowserClickTool,
    BrowserCloseTool,
    BrowserOpenTool,
    BrowserSnapshotTool,
    BrowserTypeTool,
    NovaBrowserSession,
    WebFetchUrlTool,
)
from .calendar_tool import CalendarCreateTool, CalendarListTool
from .discord_tool import DiscordSummaryTool
from .docs_tool import (
    DocIndexTool,
    DocReadTool,
    DocSearchAndSummarizeTool,
    DocSearchTool,
    DocSummarizeFolderTool,
)
from .email_imap_tool import ImapEmailListTool, ImapEmailReadTool
from .skills_tool import SkillLoadTool
from .files_tool import (
    FilesDeleteTool,
    FilesMoveTool,
    FilesOpenExplorerTool,
    FilesReadTool,
    FilesSearchTool,
)
from .gmail_tool import GmailListTool
from .modes_tool import ModesActivateTool
from .music_tool import MusicControlTool
from .news_tool import NewsBriefingTool
from .research_tool import ResearchSearchTool
from .screen_tool import (
    ScreenClickTool,
    ScreenControllerState,
    ScreenDragTool,
    ScreenFocusWindowTool,
    ScreenInspectTool,
    ScreenKeyTool,
    ScreenListWindowsTool,
    ScreenMoveCursorTool,
    ScreenOpenTool,
    ScreenCloseTool,
    ScreenScrollTool,
    ScreenTaskTool,
    ScreenTypeTool,
    UIClickTool,
    UIInspectTool,
    UISetValueTool,
)
from .scripts_tool import ScriptsRunTool
from .whatsapp_tool import WhatsAppSendTool, WhatsAppTasksTool


def build_default_registry(
    *,
    repo: NovaRepository,
    llm: LLMRouter,
    settings: NovaSettings,
    screen_state: Optional[ScreenControllerState] = None,
    screen_controller: Optional[DesktopController] = None,
    permission_store: Optional[PermissionStore] = None,
    on_mode_activated: Optional[Callable[[dict[str, Any]], None]] = None,
    on_move_cursor: Optional[Callable[[int, int], None]] = None,
) -> ToolRegistry:
    """Register all standard Nova tools."""
    registry = ToolRegistry()
    permissions = permission_store or PermissionStore(repo.local)
    s_state = screen_state or (screen_controller.state if screen_controller is not None else ScreenControllerState())
    controller = screen_controller or DesktopController(s_state, permissions=permissions)
    if getattr(controller, "permissions", None) is None:
        controller.permissions = permissions
    registry.screen_controller = controller  # type: ignore[attr-defined]
    registry.permission_store = permissions  # type: ignore[attr-defined]

    registry.register(GmailListTool(repo=repo, settings=settings))
    registry.register(CalendarListTool(settings=settings))
    registry.register(CalendarCreateTool(settings=settings))
    registry.register(WhatsAppTasksTool(repo=repo))
    registry.register(WhatsAppSendTool(settings=settings))
    registry.register(DiscordSummaryTool(repo=repo, settings=settings))
    registry.register(MusicControlTool())
    registry.register(FilesSearchTool(settings=settings))
    registry.register(FilesReadTool())
    registry.register(FilesOpenExplorerTool())
    registry.register(FilesMoveTool())
    registry.register(FilesDeleteTool())
    registry.register(ScriptsRunTool())
    registry.register(ResearchSearchTool(repo=repo))
    registry.register(NewsBriefingTool(repo=repo, llm=llm))
    registry.register(ModesActivateTool(repo=repo, on_mode_activated=on_mode_activated))

    # Document reading (MarkItDown), zero-token FTS5 BM25 search, and cached map-reduce summary
    registry.register(DocReadTool())
    registry.register(DocIndexTool())
    registry.register(DocSearchTool())
    registry.register(DocSummarizeFolderTool(llm=llm))
    registry.register(DocSearchAndSummarizeTool(llm=llm))

    # Read-only IMAP email (non-Gmail / campus accounts) & progressive-disclosure Agent Skills
    registry.register(ImapEmailListTool(settings=settings))
    registry.register(ImapEmailReadTool(settings=settings))
    registry.register(SkillLoadTool())

    # Safe web fetch (Jina Reader) & Playwright Chrome automation (isolated Chrome 136+ profile)
    browser_session = NovaBrowserSession()
    registry.browser_session = browser_session  # type: ignore[attr-defined]
    registry.register(WebFetchUrlTool())
    registry.register(BrowserOpenTool(session=browser_session))
    registry.register(BrowserSnapshotTool(session=browser_session))
    registry.register(BrowserClickTool(session=browser_session))
    registry.register(BrowserTypeTool(session=browser_session))
    registry.register(BrowserCloseTool(session=browser_session))

    # Nova cursor + desktop controller tools (Skydive-style closed-loop interaction)
    registry.register(ScreenInspectTool(llm=llm, controller=controller, permission_store=permissions))
    registry.register(ScreenTaskTool(controller=controller, llm=llm, state=s_state, permission_store=permissions))
    registry.register(ScreenClickTool(state=s_state, on_move_cursor=on_move_cursor, controller=controller))
    registry.register(ScreenMoveCursorTool(controller=controller))
    registry.register(ScreenTypeTool(controller=controller))
    registry.register(ScreenKeyTool(controller=controller))
    registry.register(ScreenScrollTool(controller=controller))
    registry.register(ScreenDragTool(controller=controller))
    registry.register(ScreenListWindowsTool(controller=controller))
    registry.register(ScreenFocusWindowTool(controller=controller))
    registry.register(ScreenOpenTool(controller=controller))
    registry.register(ScreenCloseTool(controller=controller))
    registry.register(UIInspectTool(controller=controller))
    registry.register(UIClickTool(controller=controller))
    registry.register(UISetValueTool(controller=controller))
    return registry
