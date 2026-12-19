"""The rule check, mounted at `/api/dry-run/check`: single conditions evaluated against one mail.

Read-only (`EXAMINE`, `BODY.PEEK`), nothing is written to the mailbox or the log. `all` / `any` / `not` and the rule order are worked out
by the frontend (`model/check.ts`).
"""

import re
from dataclasses import asdict, replace
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from ...db import accounts as account_repository
from ...rules.explain import explain, parse_leaf
from ..check_cache import CheckCache, CheckedMail
from ..imap_session import imap_session
from .accounts import get_session
from .mail import fetch_or_none

router = APIRouter()

MAX_LEAVES = 2000


class LocationIn(BaseModel):
    folder: str = Field(min_length=1)
    recursive: bool = False
# end class


class CheckIn(BaseModel):
    account_id: UUID
    folder: str = Field(min_length=1)
    uid: int = Field(ge=1)
    leaves: dict[str, dict[str, Any]] = Field(default_factory=dict, max_length=MAX_LEAVES, description="Concrete conditions under keys of the client's choice.")
    flags: list[str] | None = Field(default=None, description="Evaluate with these flags instead of the mail's.")
    locations: list[LocationIn] = Field(default_factory=list, max_length=MAX_LEAVES)
    refresh: bool = Field(default=False, description="Fetch the mail again instead of using the cached one.")
# end class


class ValueOut(BaseModel):
    text: str
    hit: bool | None
# end class


class LeafOut(BaseModel):
    matched: bool | None = None
    """`None` with `error` set."""
    missing: bool = False
    values: list[ValueOut] = Field(default_factory=list)
    more: int = 0
    expected: list[str] = Field(default_factory=list)
    error: str | None = None
# end class


class CheckOut(BaseModel):
    flags: list[str]
    """The mail's flags as fetched."""
    leaves: dict[str, LeafOut]
    locations: list[bool]
    """Per requested location: whether it covers the folder of the mail."""
# end class


async def checked_mail(request: Request, session: AsyncSession, body: CheckIn) -> CheckedMail:
    """The mail with bodies and the answers for the asked locations, from the cache where possible."""
    cache: CheckCache = request.app.state.check_cache
    account = await account_repository.get_account(session, body.account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="No such account.")
    # end if
    # The connection settings are part of the key, so a changed account does not answer from the old one.
    key = (account.id, account.host, account.port, account.username, account.password_encrypted, body.folder, body.uid)
    cached = None if body.refresh else cache.get(key)
    wanted = [(location.folder, location.recursive) for location in body.locations]
    if cached is not None and all(location in cached.covered for location in wanted):
        return cached
    # end if
    async with imap_session(request, session, body.account_id) as client:
        folder = await client.resolve_folder(body.folder)
        if cached is None:
            mail = await fetch_or_none(client, body.account_id, folder, body.uid)
            if mail is None:
                raise HTTPException(status_code=404, detail="No such message.")
            # end if
            await mail.load_bodies()
            cached = CheckedMail(mail)
        # end if
        for location in wanted:
            if location not in cached.covered:
                cached.covered[location] = folder in await client.expand_folder(*location)
            # end if
        # end for
    # end with
    cache.put(key, cached)
    return cached
# end def


@router.post("")
async def post_check(request: Request, body: CheckIn, session: AsyncSession = Depends(get_session)) -> CheckOut:
    """One broken condition gets an `error` of its own, the others are still answered."""
    entry = await checked_mail(request, session, body)
    mail = entry.mail if body.flags is None else replace(entry.mail, flags=frozenset(body.flags))
    now = datetime.now(UTC)
    leaves: dict[str, LeafOut] = {}
    for key, data in body.leaves.items():
        try:
            result = await explain(parse_leaf(data), mail, now)
        except ValidationError as e:
            leaves[key] = LeafOut(error="; ".join(error["msg"] for error in e.errors()))
        except (ValueError, re.error) as e:
            leaves[key] = LeafOut(error=str(e))
        else:
            leaves[key] = LeafOut.model_validate(asdict(result))
        # end try
    # end for
    return CheckOut(flags=sorted(entry.mail.flags), leaves=leaves, locations=[entry.covered[(item.folder, item.recursive)] for item in body.locations])
# end def
