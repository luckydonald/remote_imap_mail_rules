"""How one folder is watched, when it differs from the main setting."""

from uuid import UUID

from sqlalchemy import ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from ..base import Base


class FolderWatchMode(Base):
    """Only folders set to `live` or `scheduled` have a row, `auto` is stored as nothing."""

    __tablename__ = "folder_watch"

    account_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("accounts.id", ondelete="CASCADE", onupdate="CASCADE"), primary_key=True)
    #: The server's name of the folder.
    folder: Mapped[str] = mapped_column(String(1024), primary_key=True)
    mode: Mapped[str] = mapped_column(String(16))
# end class
