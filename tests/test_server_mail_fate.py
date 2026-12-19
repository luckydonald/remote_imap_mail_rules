"""What the mail browser answers for a mail that is not at its key any more: moved (by a rule, the browser or another client) or gone."""

from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient

from remote_imap_mail_rules.db import mail_events
from remote_imap_mail_rules.db.models import EventKind
from tests.fake_imap import FakeServer
from tests.test_server_mail import account_id, client, server  # noqa: F401  (fixtures)


def log(client: TestClient, work: Callable[[Any], Awaitable[Any]]) -> Any:
    async def run() -> Any:
        async with client.app.state.session_factory() as session:  # type: ignore[attr-defined]
            result = await work(session)
            await session.commit()
            return result
        # end with
    # end def
    return client.portal.call(run)  # type: ignore[union-attr]
# end def


def url(account_id: str, uid: int) -> str:
    return f"/api/mail/accounts/{account_id}/messages/{uid}"
# end def


def test_unknown_uid_is_a_plain_404(client: TestClient, account_id: str) -> None:
    response = client.get(url(account_id, 99), params={"folder": "INBOX"})
    assert (response.status_code, response.json()["detail"]) == (404, "No such message.")
# end def


def test_gone_mail_is_answered_as_gone(client: TestClient, account_id: str, server: FakeServer) -> None:
    server.delete("INBOX", 3)
    log(client, lambda s: mail_events.record_event(s, UUID(account_id), "INBOX", 3, EventKind.user_action, message_id="<m3@x>", detail={"type": "gone"}))
    detail = client.get(url(account_id, 3), params={"folder": "INBOX"}).json()["detail"]
    assert detail["status"] == "gone"
# end def


def test_rule_move_is_answered_with_the_new_place(client: TestClient, account_id: str, server: FakeServer) -> None:
    server.delete("INBOX", 3)
    acc = UUID(account_id)
    log(client, lambda s: mail_events.record_event(s, acc, "INBOX", 3, EventKind.action, message_id="<m3@x>", rule_name="r", detail={"type": "move", "status": "done", "folder": "Sent"}))
    log(client, lambda s: mail_events.record_event(s, acc, "Sent", 7, EventKind.action, message_id="<m3@x>", rule_name="r", detail={"type": "moved_in", "status": "done", "from": {"account_id": account_id, "folder": "INBOX", "uid": 3}}))
    detail = client.get(url(account_id, 3), params={"folder": "INBOX"}).json()["detail"]
    assert (detail["status"], detail["folder"], detail["uid"]) == ("moved", "Sent", 7)
# end def


def test_move_by_another_client_links_in_either_order(client: TestClient, account_id: str) -> None:
    acc = UUID(account_id)

    async def seen_first(s: Any) -> bool:
        seen = await mail_events.record_event(s, acc, "Sent", 5, EventKind.first_seen, message_id="<a@x>")
        assert not await mail_events.link_after(s, seen)
        gone = await mail_events.record_event(s, acc, "INBOX", 1, EventKind.user_action, message_id="<a@x>", detail={"type": "gone"})
        return await mail_events.link_after(s, gone)
    # end def

    async def gone_first(s: Any) -> bool:
        gone = await mail_events.record_event(s, acc, "INBOX", 2, EventKind.user_action, message_id="<b@x>", detail={"type": "gone"})
        assert not await mail_events.link_after(s, gone)
        seen = await mail_events.record_event(s, acc, "Sent", 6, EventKind.first_seen, message_id="<b@x>")
        return await mail_events.link_after(s, seen)
    # end def

    assert log(client, seen_first) and log(client, gone_first)
    fate = log(client, lambda s: mail_events.find_fate(s, acc, "INBOX", 1))
    assert (fate.status, fate.folder, fate.uid) == ("moved", "Sent", 5)
    fate = log(client, lambda s: mail_events.find_fate(s, acc, "INBOX", 2))
    assert (fate.status, fate.folder, fate.uid) == ("moved", "Sent", 6)
# end def


def test_ambiguous_message_id_is_not_linked(client: TestClient, account_id: str) -> None:
    acc = UUID(account_id)

    async def work(s: Any) -> bool:
        await mail_events.record_event(s, acc, "Sent", 5, EventKind.first_seen, message_id="<c@x>")
        await mail_events.record_event(s, acc, "Entw&APw-rfe", 5, EventKind.first_seen, message_id="<c@x>")
        gone = await mail_events.record_event(s, acc, "INBOX", 1, EventKind.user_action, message_id="<c@x>", detail={"type": "gone"})
        return await mail_events.link_after(s, gone)
    # end def

    assert not log(client, work)
# end def


def test_gone_mail_is_searched_in_other_folders(client: TestClient, account_id: str, server: FakeServer) -> None:
    server.delete("INBOX", 3)
    server.add("Sent", 9, "moved by someone", message_id="<found@x>")
    log(client, lambda s: mail_events.record_event(s, UUID(account_id), "INBOX", 3, EventKind.user_action, message_id="<found@x>", detail={"type": "gone"}))
    detail = client.get(url(account_id, 3), params={"folder": "INBOX"}).json()["detail"]
    assert (detail["status"], detail["folder"], detail["uid"]) == ("moved", "Sent", 9)
# end def




def verify(client: TestClient, account_id: str, folder: str, mails: list[dict[str, Any]], uidvalidity: int | None = None) -> dict[str, Any]:
    body = {"folders": [{"folder": folder, "uidvalidity": uidvalidity, "mails": mails}]}
    response = client.post(f"/api/mail/accounts/{account_id}/verify", json=body)
    assert response.status_code == 200, response.text
    return response.json()["folders"][0]  # type: ignore[no-any-return]
# end def


def test_verify_keeps_present_mails_and_reports_deleted_ones(client: TestClient, account_id: str, server: FakeServer) -> None:
    server.delete("INBOX", 3)
    result = verify(client, account_id, "INBOX", [{"uid": 2}, {"uid": 3}])
    assert result["missing"] == [{"uid": 3, "status": "gone", "to": None}]
    assert not result["reset"]
# end def


def test_verify_follows_a_logged_rule_move(client: TestClient, account_id: str, server: FakeServer) -> None:
    server.delete("INBOX", 3)
    acc = UUID(account_id)
    log(client, lambda s: mail_events.record_event(s, acc, "INBOX", 3, EventKind.action, message_id="<m3@x>", rule_name="r", detail={"type": "move", "status": "done", "folder": "Sent"}))
    log(client, lambda s: mail_events.record_event(s, acc, "Sent", 7, EventKind.action, message_id="<m3@x>", rule_name="r", detail={"type": "moved_in", "status": "done", "from": {"account_id": account_id, "folder": "INBOX", "uid": 3}}))
    missing = verify(client, account_id, "INBOX", [{"uid": 3}])["missing"][0]
    assert (missing["status"], missing["to"]["folder"], missing["to"]["uid"]) == ("moved", "Sent", 7)
# end def


def test_verify_finds_a_move_by_message_id(client: TestClient, account_id: str, server: FakeServer) -> None:
    server.delete("INBOX", 3)
    server.add("Sent", 9, "moved by someone", message_id="<found@x>")
    missing = verify(client, account_id, "INBOX", [{"uid": 3, "message_id": "<found@x>"}])["missing"][0]
    assert (missing["status"], missing["to"]["folder"], missing["to"]["uid"]) == ("moved", "Sent", 9)
    assert missing["to"]["uidvalidity"] == server.folders["Sent"].uidvalidity
# end def


def test_verify_does_not_guess_between_copies(client: TestClient, account_id: str, server: FakeServer) -> None:
    server.delete("INBOX", 3)
    server.add("Sent", 9, "copy", message_id="<twice@x>")
    server.add("Entw&APw-rfe", 9, "copy", message_id="<twice@x>")
    assert verify(client, account_id, "INBOX", [{"uid": 3, "message_id": "<twice@x>"}])["missing"][0]["status"] == "gone"
# end def


def test_verify_of_a_changed_uidvalidity_and_a_removed_folder(client: TestClient, account_id: str, server: FakeServer) -> None:
    result = verify(client, account_id, "INBOX", [{"uid": 3}], uidvalidity=server.folders["INBOX"].uidvalidity + 1)
    assert result["reset"] and result["missing"] == []
    assert verify(client, account_id, "Removed", [{"uid": 3}])["missing"] == [{"uid": 3, "status": "gone", "to": None}]
# end def


def test_verify_refuses_line_breaks_in_a_message_id(client: TestClient, account_id: str) -> None:
    body = {"folders": [{"folder": "INBOX", "mails": [{"uid": 3, "message_id": "<a>\r\nx LOGOUT"}]}]}
    assert client.post(f"/api/mail/accounts/{account_id}/verify", json=body).status_code == 422
# end def


def test_the_search_result_outlives_the_404(client: TestClient, account_id: str, server: FakeServer) -> None:
    server.delete("INBOX", 3)
    server.add("Sent", 9, "moved by someone", message_id="<found@x>")
    acc = UUID(account_id)
    log(client, lambda s: mail_events.record_event(s, acc, "INBOX", 3, EventKind.user_action, message_id="<found@x>", detail={"type": "gone"}))
    assert client.get(url(account_id, 3), params={"folder": "INBOX"}).status_code == 404
    events = log(client, lambda s: mail_events.list_events(s, acc, "INBOX", 3))
    assert events[0].detail["moved_to"]["uid"] == 9
# end def
