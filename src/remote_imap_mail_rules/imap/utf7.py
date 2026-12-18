"""Modified UTF-7 (RFC 3501, 5.1.3) as IMAP servers send folder names. Only used to show names, the wire name is kept as is."""

import base64
import re

SHIFTED_RE = re.compile(r"&([^-]*)-")


def decode_shifted(match: re.Match[str]) -> str:
    encoded = match.group(1)
    if not encoded:
        return "&"
    # end if
    padded = encoded.replace(",", "/")
    padded += "=" * (-len(padded) % 4)
    try:
        return base64.b64decode(padded).decode("utf-16-be")
    except (ValueError, UnicodeDecodeError):
        return match.group(0)
    # end try
# end def


def decode_folder_name(name: str) -> str:
    """`Entw&APw-rfe` becomes `Entwürfe`. Names that are no valid modified UTF-7 are returned unchanged."""
    return SHIFTED_RE.sub(decode_shifted, name)
# end def


def encode_folder_name(name: str) -> str:
    """`Entwürfe` becomes `Entw&APw-rfe`. A name of printable ASCII only is returned unchanged, it is plain or already encoded."""
    if all(0x20 <= ord(char) <= 0x7E for char in name):
        return name
    # end if
    out: list[str] = []
    run: list[str] = []

    def flush() -> None:
        if run:
            encoded = base64.b64encode("".join(run).encode("utf-16-be")).decode("ascii").rstrip("=").replace("/", ",")
            out.append(f"&{encoded}-")
            run.clear()
        # end if
    # end def

    for char in name:
        if 0x20 <= ord(char) <= 0x7E:
            flush()
            out.append("&-" if char == "&" else char)
        else:
            run.append(char)
        # end if
    # end for
    flush()
    return "".join(out)
# end def
