"""How the watcher watches each folder: `/api/watch`."""

from uuid import UUID

from fastapi.testclient import TestClient

from remote_imap_mail_rules.server.watcher import WatchedFolders

from .test_server_accounts import BODY
from .test_server_events import client  # noqa: F401 - `client` is a fixture

FOLDERS = ["INBOX", *(f"Lists/{number:02}" for number in range(1, 11))]


def setup(client: TestClient) -> str:  # noqa: F811
    account_id: str = client.post("/api/accounts", json=BODY).json()["id"]
    watcher = client.app.state.watcher  # type: ignore[attr-defined]
    watcher.folders[UUID(account_id)] = WatchedFolders(FOLDERS, idle=True, live_max=11)
    return account_id
# end def


def modes(answer: dict) -> dict[str, tuple[str, bool, str]]:
    [account] = answer["accounts"]
    return {folder["folder"]: (folder["mode"], folder["live"], folder["reason"]) for folder in account["folders"]}
# end def


def test_shows_what_each_folder_gets(client: TestClient) -> None:  # noqa: F811
    setup(client)
    answer = client.get("/api/watch").json()
    assert answer["mode"] == "auto"
    assert answer["accounts"][0]["live_count"] == 1
    assert modes(answer)["INBOX"] == ("auto", True, "inbox")
    assert modes(answer)["Lists/01"] == ("auto", False, "many_folders")
# end def


def test_stores_the_main_setting_and_single_folders(client: TestClient) -> None:  # noqa: F811
    account_id = setup(client)
    answer = client.put("/api/watch", json={"folders": [{"account_id": account_id, "folder": "Lists/03", "mode": "live"}]}).json()
    assert modes(answer)["Lists/03"] == ("live", True, "folder_setting")

    client.put("/api/watch", json={"mode": "live"})
    answer = client.get("/api/watch").json()
    assert answer["mode"] == "live"
    assert answer["accounts"][0]["live_count"] == 11

    client.put("/api/watch", json={"mode": "auto", "folders": [{"account_id": account_id, "folder": "Lists/03", "mode": "auto"}]})
    assert modes(client.get("/api/watch").json())["Lists/03"] == ("auto", False, "many_folders")
# end def


def test_folder_settings_follow_a_changed_account_id(client: TestClient) -> None:  # noqa: F811
    account_id = setup(client)
    client.put("/api/watch", json={"folders": [{"account_id": account_id, "folder": "INBOX", "mode": "scheduled"}]})
    new_id = "11111111-2222-3333-4444-555555555555"
    assert client.put(f"/api/accounts/{account_id}", json={**BODY, "id": new_id}).status_code == 200
    watcher = client.app.state.watcher  # type: ignore[attr-defined]
    watcher.folders[UUID(new_id)] = WatchedFolders(FOLDERS, idle=True, live_max=11)
    assert modes(client.get("/api/watch").json())["INBOX"] == ("scheduled", False, "folder_setting")
# end def


def test_rejects_an_unknown_account_and_mode(client: TestClient) -> None:  # noqa: F811
    setup(client)
    unknown = {"account_id": "00000000-0000-0000-0000-000000000000", "folder": "INBOX", "mode": "live"}
    assert client.put("/api/watch", json={"folders": [unknown]}).status_code == 404
    assert client.put("/api/watch", json={"mode": "sometimes"}).status_code == 422
# end def
