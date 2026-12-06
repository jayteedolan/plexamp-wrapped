"""Abstract interface every data source implements."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List, Optional

from ..models import Play, User


class Source(ABC):
    """A place listening history can be read from."""

    #: Short identifier used on the command line.
    name = "source"

    @abstractmethod
    def list_users(self) -> List[User]:
        """Return the accounts that can be reported on."""

    @abstractmethod
    def fetch_plays(self, user: Optional[User]) -> List[Play]:
        """Return *all* music plays for ``user`` (or everyone if ``None``)."""

    def enrich(self, plays: List[Play]) -> None:  # noqa: B027 - optional hook
        """Fill in genres / durations for the (already filtered) plays, in place."""

    def artwork(self):
        """Return an ArtworkProvider, or ``None`` if the source cannot supply images."""
        return None

    def close(self) -> None:  # noqa: B027 - optional hook
        pass
