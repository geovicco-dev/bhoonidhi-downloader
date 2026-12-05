"""Query namespace — ``client.query.*``.

Search the portal and manage saved queries. ``create``, ``refresh``, and
``download`` reach the portal; the rest work on the local query store.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING

from bhoonidhi_downloader.core.download import DownloadOutcome
from bhoonidhi_downloader.core.query import command as _query
from bhoonidhi_downloader.exceptions import BhoonidhiValidationError
from bhoonidhi_downloader.schemas import QuerySchema, Selection
from bhoonidhi_downloader.sdk._select import normalize_select

if TYPE_CHECKING:
    from bhoonidhi_downloader.sdk.client import BhoonidhiClient


class QueryNamespace:
    """The ``query`` commands, reachable as ``client.query``."""

    def __init__(self, client: BhoonidhiClient) -> None:
        self._client = client

    def create(
        self,
        start_date: datetime,
        end_date: datetime,
        satellite: str | None = None,
        minx: float | None = None,
        maxx: float | None = None,
        miny: float | None = None,
        maxy: float | None = None,
        sensor: str | None = None,
        lat: float | None = None,
        lon: float | None = None,
        radius_km: float | None = None,
        name: str | None = None,
        description: str | None = None,
        selections: list[Selection] | None = None,
        save: bool = True,
        slug: str | None = None,
        product: str | None = None,
        on_progress: Callable[[str], None] | None = None,
    ) -> QuerySchema | None:
        """Search an AOI + date range, returning the matching scenes.

        The AOI is either a bounding box (minx/maxx/miny/maxy) or a point
        plus radius (lat/lon/radius_km) — give exactly one of the two.

        Targets are given as ``satellite`` with an optional ``sensor`` and
        ``product`` for one mission, or as ``selections`` — a list of
        :class:`~bhoonidhi_downloader.schemas.Selection`, each naming a
        satellite and optionally a sensor and product — for several.
        Giving both forms is an error. ``product="Others"`` selects a
        product whose portal name has no suffix.

        By default (``save=True``) the result is persisted as a named query
        under ``~/.bhoonidhi/queries/`` and the returned query carries its
        slug. Pass ``save=False`` for a stateless search: the search runs
        identically but nothing is written to disk and no slug is generated
        — the returned query is ephemeral, with ``.scenes`` populated, for
        callers that only want the scene list.

        Pass ``slug`` to save under that name instead of a generated one, so
        it is known before the search runs. Lower-case letters, digits and
        single hyphens only; a saved query with the same slug is replaced.

        ``on_progress`` is called with a short status string as each page
        arrives (``"Fetched 12 scenes…"``). Nothing is printed otherwise.

        Returns the query, or None if nothing matched. Mirrors
        ``bhd query create``.
        """
        resolved = self._resolve_selections(satellite, sensor, product, selections)
        return _query.run_query_create(
            start_date,
            end_date,
            resolved,
            minx=minx,
            maxx=maxx,
            miny=miny,
            maxy=maxy,
            lat=lat,
            lon=lon,
            radius_km=radius_km,
            name=name,
            description=description,
            save=save,
            slug=slug,
            on_progress=on_progress,
        )

    @staticmethod
    def _resolve_selections(
        satellite: str | None,
        sensor: str | None,
        product: str | None,
        selections: list[Selection] | None,
    ) -> list[Selection]:
        """Reconcile ``selections`` with the single-mission scalar form.

        Exactly one form must be given. ``satellite`` (+ optional
        ``sensor`` and ``product``) becomes a single-element list;
        ``selections`` is used as-is. Supplying both, or neither, is a
        usage error.
        """
        if selections is not None:
            if satellite is not None or sensor is not None or product is not None:
                raise BhoonidhiValidationError(
                    "Give either selections or satellite/sensor/product, not both."
                )
            return selections
        if satellite is None:
            raise BhoonidhiValidationError(
                "A satellite selection is required (pass selections=... "
                "or satellite=...)."
            )
        return [Selection(satellite=satellite, sensor=sensor, product=product)]

    def list(self) -> list[QuerySchema]:
        """Return every saved query. Mirrors ``bhd query list``."""
        return _query.run_query_list()

    def show(self, slug: str) -> QuerySchema:
        """Return a saved query by slug. Mirrors ``bhd query show``.

        Raises ``BhoonidhiNotFoundError`` if the slug is unknown.
        """
        return _query.run_query_show(slug)

    def rename(
        self, slug: str, name: str | None = None, description: str | None = None
    ) -> QuerySchema:
        """Update a query's name/description. Mirrors ``bhd query rename``."""
        return _query.run_query_rename(slug, name=name, description=description)

    def fork(self, slug: str, name: str | None = None) -> QuerySchema:
        """Clone a query under a new slug. Mirrors ``bhd query fork``."""
        return _query.run_query_fork(slug, name=name)

    def rm(self, slug: str) -> None:
        """Delete a saved query. Mirrors ``bhd query rm``.

        Raises ``BhoonidhiNotFoundError`` if the slug is unknown.
        """
        _query.run_query_rm(slug)

    def refresh(
        self, slug: str, on_progress: Callable[[str], None] | None = None
    ) -> tuple[QuerySchema, int | None]:
        """Re-query for newer scenes. Mirrors ``bhd query refresh``.

        ``on_progress`` receives the same status strings as ``create``.

        Returns ``(query, added_count)``; ``added_count`` is None if the
        query was already up to date.
        """
        return _query.run_query_refresh(slug, on_progress=on_progress)

    def download(
        self,
        slug: str,
        out: str,
        select: list[int | str] | None = None,
        parallel: int = 4,
        force: bool = False,
        on_progress: Callable[[str, int, int | None], None] | None = None,
    ) -> list[DownloadOutcome]:
        """Download a query's open-access scenes to ``out``.

        Mirrors ``bhd query download``. Uses the client's held session — log
        in first. Priced/on-order scenes are skipped; ``on_progress`` is
        called with ``(scene_id, bytes_so_far, total_bytes)`` as data arrives.

        ``select`` narrows the download to specific scenes: an ``int`` is a
        1-based index into the query, a ``str`` is a full scene ID. Omit it
        to download the whole query. Example: ``select=[1, 2, 3]``.

        Raises:
            BhoonidhiAuthError: if the client isn't authenticated.
            BhoonidhiNotFoundError: if the slug is unknown.
            BhoonidhiValidationError: if a ``select`` entry isn't a plain
                index or scene ID.
        """
        account = self._client.require_account()
        return _query.run_query_download(
            slug,
            out,
            account.jwt,
            select=normalize_select(select),
            parallel=parallel,
            force=force,
            on_progress=on_progress,
        )
