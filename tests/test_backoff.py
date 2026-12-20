"""How long the watcher waits before it tries the mail server again."""

from aioimaplib import Response

from remote_imap_mail_rules.backoff import Backoff
from remote_imap_mail_rules.imap.client import ImapLoginError


def delays(error: Exception, count: int = 9) -> list[float]:
    backoff = Backoff()
    return [backoff.delay(error) for _ in range(count)]
# end def


def test_doubles_up_to_a_quarter_of_an_hour_and_starts_over_after_a_reset() -> None:
    assert delays(OSError())[:7] == [30, 60, 120, 240, 480, 900, 900]
    backoff = Backoff()
    backoff.delay(OSError())
    backoff.reset()
    assert backoff.delay(OSError()) == 30
# end def


def test_a_limit_starts_at_five_minutes() -> None:
    assert delays(ImapLoginError(Response("NO", [b"[LIMIT] too many"])))[:3] == [300, 600, 900]
# end def


def test_a_rejected_password_waits_up_to_an_hour() -> None:
    assert delays(ImapLoginError(Response("NO", [b"[AUTHENTICATIONFAILED] no"])))[-3:] == [1920, 3600, 3600]
# end def
