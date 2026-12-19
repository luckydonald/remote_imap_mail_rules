"""Keeps the mails of the rule check for a few minutes, so an edited condition is answered without another IMAP login."""

import time
from collections import OrderedDict
from collections.abc import Callable, Hashable
from dataclasses import dataclass, field

from ..mail import Mail

TTL = 300.0
MAX_MAILS = 8


@dataclass
class CheckedMail:
    mail: Mail
    """With the bodies already loaded, the connection it came from is closed."""
    covered: dict[tuple[str, bool], bool] = field(default_factory=dict)
    """Per location `(folder, recursive)`: whether the folder of the mail is part of it."""
# end class


class CheckCache:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.entries: OrderedDict[Hashable, tuple[float, CheckedMail]] = OrderedDict()
    # end def

    def get(self, key: Hashable) -> CheckedMail | None:
        found = self.entries.get(key)
        if found is None or self.clock() - found[0] > TTL:
            self.entries.pop(key, None)
            return None
        # end if
        self.entries.move_to_end(key)
        return found[1]
    # end def

    def put(self, key: Hashable, entry: CheckedMail) -> None:
        self.entries[key] = (self.clock(), entry)
        self.entries.move_to_end(key)
        while len(self.entries) > MAX_MAILS:
            self.entries.popitem(last=False)
        # end while
    # end def
# end class
