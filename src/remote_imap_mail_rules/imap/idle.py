"""Starting and ending `IDLE`, so that `DONE` is sent at most once per `IDLE`.

The server answers a second `DONE` with `BAD`, which `aioimaplib` cannot match to a command: its reader raises, and the connection is dead but open.
Both the watcher and `release()` end an `IDLE`, the latter also while the former is still waiting for the reply.
"""

import asyncio
from weakref import WeakSet

from .connection import ImapConnection

IDLE_DONE_WAIT_SECONDS = 5.0

done_sent: WeakSet[ImapConnection] = WeakSet()


async def start_idle(connection: ImapConnection, timeout: float) -> None:
    done_sent.discard(connection)
    await connection.idle_start(timeout=timeout)
# end def


async def end_idle(connection: ImapConnection) -> bool:
    """Sends `DONE` unless that already happened, then waits for the tagged reply to `IDLE`. `False` if it did not come in time."""
    if not connection.has_pending_idle():
        return True
    # end if
    if connection not in done_sent:
        done_sent.add(connection)
        connection.idle_done()
    # end if
    try:
        async with asyncio.timeout(IDLE_DONE_WAIT_SECONDS):
            while connection.has_pending_idle():
                await asyncio.sleep(0.01)
            # end while
        # end with
    except TimeoutError:
        return False
    # end try
    return True
# end def
