"""How long to wait before trying the mail server again."""

from .imap.client import ImapLoginError


class Backoff:
    """Doubles from `first` with every failure in a row. With the default `first` of 30 s the delays end at 15 minutes.

    A `[LIMIT]` answer starts at 5 minutes, since asking again soon only keeps the server full.
    A rejected password goes up to an hour: it does not get right by itself, and many failed logins get an IP banned.
    """

    def __init__(self, first: float = 30.0) -> None:
        self.first = first
        self.failures = 0
    # end def

    def reset(self) -> None:
        self.failures = 0
    # end def

    def delay(self, error: BaseException) -> float:
        """The wait after this failure, which is counted."""
        rejected = isinstance(error, ImapLoginError) and not error.transient
        limited = isinstance(error, ImapLoginError) and error.limit
        start = self.first * 10 if limited else self.first
        longest = self.first * (120 if rejected else 30)
        # Capped, so that the power stays a sensible number after days of failures.
        delay = min(start * 2 ** min(self.failures, 16), longest)
        self.failures += 1
        return delay
    # end def
# end class
