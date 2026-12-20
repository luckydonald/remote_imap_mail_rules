"""How many connections may be open at once per mailbox login.

Mail servers count connections per user and IP (Dovecot: `mail_max_userip_connections`), so the limit is shared by everything that uses
the same host, port and username: the watcher, the actions, the mail browser and the dry run, also across two account entries.
"""

import asyncio
from weakref import WeakKeyDictionary

from ..config import ImapSettings

Key = tuple[str, int, str, int]

#: Per event loop, because a semaphore stays bound to the loop it was first waited on.
semaphores: WeakKeyDictionary[asyncio.AbstractEventLoop, dict[Key, asyncio.Semaphore]] = WeakKeyDictionary()


def connection_limit(settings: ImapSettings) -> asyncio.Semaphore:
    """One slot per open connection of this login."""
    key = (settings.imap_host.lower(), settings.imap_port, settings.imap_username, settings.imap_max_connections)
    of_loop = semaphores.setdefault(asyncio.get_running_loop(), {})
    if key not in of_loop:
        of_loop[key] = asyncio.Semaphore(settings.imap_max_connections)
    # end if
    return of_loop[key]
# end def
