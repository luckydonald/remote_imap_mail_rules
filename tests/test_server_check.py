"""The rule check API, against the FakeServer."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from remote_imap_mail_rules.server.check_cache import MAX_MAILS, TTL, CheckCache, CheckedMail

from .conftest import make_mail
from .fake_imap import FakeServer
from .test_server_accounts import BODY
from .test_server_dry_run import make_server, run_client

SUBJECT = {"type": "text", "field": "subject", "operator": "contains", "value": "invoice"}
SEEN = {"type": "bool", "field": "seen"}


@pytest.fixture
def server() -> FakeServer:
    return make_server()
# end def


@pytest.fixture
def client(tmp_path: Path, server: FakeServer) -> Iterator[TestClient]:
    yield from run_client(tmp_path, server, actions_enabled=False)
# end def


@pytest.fixture
def account(client: TestClient) -> str:
    return client.post("/api/accounts", json=BODY).json()["id"]
# end def


def check(client: TestClient, account: str, uid: int = 1, **body: object) -> dict:
    response = client.post("/api/dry-run/check", json={"account_id": account, "folder": "INBOX", "uid": uid, **body})
    assert response.status_code == 200, response.text
    return response.json()
# end def


def test_answers_leaves_and_locations_without_writing(client: TestClient, server: FakeServer, account: str) -> None:
    before = len(server.commands)
    data = check(
        client, account, leaves={"a": SUBJECT, "b": SEEN, "bad": {"type": "all", "conditions": []}, "regex": {**SUBJECT, "operator": "regex", "value": "("}},
        locations=[{"folder": "INBOX"}, {"folder": "Archive"}],
    )
    assert data["leaves"]["a"]["matched"] is True and data["leaves"]["b"]["matched"] is False
    assert data["leaves"]["a"]["values"] == [{"text": "invoice one", "hit": True}]
    assert data["leaves"]["bad"]["error"] and data["leaves"]["bad"]["matched"] is None
    assert data["leaves"]["regex"]["error"]
    assert data["locations"] == [True, False] and data["flags"] == []
    sent = " ".join(str(command) for command in server.commands[before:]).upper()
    assert not any(word in sent for word in ("STORE", "APPEND", "MOVE", "EXPUNGE", "COPY"))
# end def


def test_flags_override_and_cache(client: TestClient, server: FakeServer, account: str) -> None:
    check(client, account, leaves={"b": SEEN})
    connections = len(server.commands)
    assert check(client, account, leaves={"b": SEEN}, flags=["\\Seen"])["leaves"]["b"]["matched"] is True
    assert check(client, account, leaves={"a": SUBJECT})["leaves"]["a"]["matched"] is True
    assert len(server.commands) == connections  # answered from the cache
    check(client, account, leaves={"a": SUBJECT}, locations=[{"folder": "INBOX"}])  # an unknown location needs the server
    assert len(server.commands) > connections
    connections = len(server.commands)
    check(client, account, refresh=True)
    assert len(server.commands) > connections
# end def


def test_gone_mail_and_unknown_account(client: TestClient, account: str) -> None:
    assert client.post("/api/dry-run/check", json={"account_id": account, "folder": "INBOX", "uid": 99}).status_code == 404
    unknown = "00000000-0000-4000-8000-000000000000"
    assert client.post("/api/dry-run/check", json={"account_id": unknown, "folder": "INBOX", "uid": 1}).status_code == 404
# end def


def test_cache_expires_and_is_bounded() -> None:
    now = [0.0]
    cache = CheckCache(lambda: now[0])
    entry = CheckedMail(make_mail())
    cache.put("old", entry)
    assert cache.get("old") is entry
    now[0] = TTL + 1
    assert cache.get("old") is None
    for key in range(MAX_MAILS + 1):
        cache.put(key, entry)
    # end for
    assert cache.get(0) is None and cache.get(MAX_MAILS) is entry
# end def
