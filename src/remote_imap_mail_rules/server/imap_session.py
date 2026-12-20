"""Opens an IMAP connection for one request and turns IMAP failures into HTTP errors."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

import aioimaplib
from fastapi import HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import accounts as repository
from ..db.crypto import CryptoError
from ..imap.client import ConnectionFactory, ImapClient, ImapError, ImapLimitError, ImapLoginError
from .settings import ServerSettings

MAX_CONNECTIONS = 3
"""How many connections of one account the requests of the browser open at once; mail servers cap them per user and IP, and the watcher needs some too."""


def mail_server_error(status: int, code: str, message: str, server: str | None = None) -> HTTPException:
    """The answer for a failing mail server: `message` is a sentence for the user, `server` what the mail server itself said."""
    return HTTPException(status_code=status, detail={"code": code, "message": message, "server": server or None})
# end def


def connection_slot(request: Request, account_id: UUID) -> asyncio.Semaphore:
    slots: dict[UUID, asyncio.Semaphore] = request.app.state.imap_slots
    return slots.setdefault(account_id, asyncio.Semaphore(MAX_CONNECTIONS))
# end def


@asynccontextmanager
async def imap_session(request: Request, session: AsyncSession, account_id: UUID) -> AsyncIterator[ImapClient]:
    """404 for an unknown account, 503 if the password cannot be decrypted, 424 if the server rejects the login, 429 if it has too many connections,
    502 / 504 if it fails otherwise. The mail server's failures have the `detail` of `mail_server_error`.

    At most `MAX_CONNECTIONS` per account are open at once, further requests wait for one. `IMAP_MAX_CONNECTIONS`
    limits all connections of the mailbox login, see `imap/limits.py`. 424 and 429 and not a 5xx: a wrong password or a full
    server is no bug, and the Sentry integrations report every 5xx `HTTPException`. The login itself is noted on the account by
    `login_log.recording_factory`.
    """
    settings: ServerSettings = request.app.state.settings
    factory: ConnectionFactory = request.app.state.imap_factory
    account = await repository.get_account(session, account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="No such account.")
    # end if
    try:
        imap_settings = repository.imap_settings(account, settings.secret_key)
    except CryptoError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    # end try
    # Ends the read transaction, so the login can be noted on the account (SQLite allows one writer and no open readers).
    await session.commit()
    slot = connection_slot(request, account_id)
    try:
        async with asyncio.timeout(imap_settings.imap_timeout):
            await slot.acquire()
        # end with
    except TimeoutError as e:
        raise mail_server_error(429, "imap_limit", "Too many requests are waiting for the mail server, try again in a moment.") from e
    # end try
    try:
        async with ImapClient(imap_settings, factory) as client:
            yield client
        # end with
    except TimeoutError as e:
        raise mail_server_error(504, "imap_timeout", "The mail server did not answer in time.") from e
    except ImapLoginError as e:
        if e.limit:
            raise mail_server_error(429, "imap_limit", "The mail server refused the login, it has too many connections open.", e.server_text) from e
        # end if
        if e.transient:
            raise mail_server_error(502, "imap_failed", "The mail server could not log us in right now.", e.server_text) from e
        # end if
        raise mail_server_error(424, "imap_login", "The mail server rejected the login.", e.server_text) from e
    except ImapLimitError as e:
        raise mail_server_error(429, "imap_limit", "All connections to the mail server are in use, try again in a moment.") from e
    except ImapError as e:
        raise mail_server_error(502, "imap_failed", "The mail server failed.", e.server_text) from e
    except (aioimaplib.AioImapException, OSError) as e:
        raise mail_server_error(502, "imap_failed", "The mail server could not be reached or broke off.", str(e)) from e
    finally:
        slot.release()
    # end try
# end def
