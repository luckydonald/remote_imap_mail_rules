"""All connections of one mailbox login share a limit."""

import asyncio

import pytest
from aioimaplib import Response

from remote_imap_mail_rules.actions import ActionRunner
from remote_imap_mail_rules.imap.client import ImapClient, ImapLimitError, ImapLoginError
from remote_imap_mail_rules.rules.loader import parse_rules

from .fake_imap import FakeServer
from .test_imap import ACCOUNT, make_settings


def open_connections(server: FakeServer) -> int:
    return sum(not connection.protocol.transport.closed for connection in server.connections)  # type: ignore[union-attr]
# end def


async def test_no_more_than_the_limit_is_open_and_a_close_frees_a_slot() -> None:
    server = FakeServer()
    settings = make_settings(imap_max_connections=5)
    clients = [ImapClient(settings, server.connect) for _ in range(5)]
    for client in clients:
        await client.connect()
    # end for
    waiting = asyncio.create_task(ImapClient(settings, server.connect).connect())
    await asyncio.sleep(0.05)
    assert not waiting.done() and open_connections(server) == 5

    await clients[0].close()
    await asyncio.wait_for(waiting, 1)
    assert open_connections(server) == 5
# end def


async def test_gives_up_after_the_timeout_and_other_logins_are_not_affected() -> None:
    server = FakeServer()
    settings = make_settings(imap_max_connections=5, imap_timeout=0.05)
    for _ in range(5):
        await ImapClient(settings, server.connect).connect()
    # end for
    with pytest.raises(ImapLimitError):
        await ImapClient(settings, server.connect).connect()
    # end with
    await ImapClient(make_settings(imap_max_connections=5, imap_username="somebody else"), server.connect).connect()
# end def


async def test_a_failed_or_cancelled_login_frees_its_slot() -> None:
    server = FakeServer()
    settings = make_settings(imap_max_connections=5, imap_timeout=0.5)
    server.login_answer = Response("NO", [b"nope"])
    for _ in range(6):
        with pytest.raises(ImapLoginError):
            await ImapClient(settings, server.connect).connect()
        # end with
    # end for
    server.login_answer = None
    for _ in range(6):
        task = asyncio.create_task(ImapClient(settings, server.connect).connect())
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    # end for
    for _ in range(5):
        await ImapClient(settings, server.connect).connect()
    # end for
# end def


async def test_the_action_runner_closes_its_connection_when_idle() -> None:
    server = FakeServer()
    server.add("INBOX", 1, "invoice")
    rules = parse_rules(f"rules:\n  - name: r\n    locations: [{{account_id: {ACCOUNT}}}]\n    when: {{type: bool, field: seen}}\n")
    runner = ActionRunner(make_settings(), rules, server.connect)
    runner.idle_close_seconds = 0.05
    async with ImapClient(make_settings(), server.connect) as client:
        await client.examine("INBOX")
        [mail] = await client.fetch_new(ACCOUNT, "INBOX", 0)
    # end with
    await runner.run(mail)
    assert open_connections(server) == 1
    await asyncio.sleep(0.15)
    assert open_connections(server) == 0
    assert await runner.run(mail) is not None
    await runner.close()
    assert open_connections(server) == 0
# end def
