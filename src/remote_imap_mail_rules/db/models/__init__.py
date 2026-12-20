"""All models; importing this package registers every table on `Base.metadata`."""

from .account import Account
from .folder_watch_mode import FolderWatchMode
from .git_settings import GitSettings
from .mail_event import EventKind, MailEvent
from .mcp_token import McpToken
from .rule import Rule
from .template import Template
from .user_settings import UserSettings

__all__ = ["Account", "EventKind", "FolderWatchMode", "GitSettings", "MailEvent", "McpToken", "Rule", "Template", "UserSettings"]
