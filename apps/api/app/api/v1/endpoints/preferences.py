"""/api/v1/me/ui-preferences — per-user shell layout (customizable panels).

Stores only presentation choices: the order and visibility of sidebar modules, top-bar
links, Control Center widgets (with their widths) and the panels on every page (order,
hidden, collapsed), plus the sidebar width. It never affects access:
the web app still hides modules the user may not open, and every API enforces its own
permissions. Keys are validated against a strict pattern; unknown keys are ignored by
the web app, so a stale list can never break the shell.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert

from app.api.v1.endpoints.auth import get_limiter
from app.core.auth import Principal, enforce_trusted_origin, get_principal, require_csrf
from app.core.rate_limit import RateLimiter
from app.db.models import UserUiPreferences

router = APIRouter(
    prefix="/me/ui-preferences",
    tags=["preferences"],
    dependencies=[Depends(enforce_trusted_origin)],
)

Key = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")]
KeyList = Annotated[list[Key], Field(default_factory=list, max_length=40)]

SIDEBAR_MIN_PX = 208
SIDEBAR_MAX_PX = 400


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Ordered(_Strict):
    order: KeyList
    hidden: KeyList

    @field_validator("order", "hidden")
    @classmethod
    def _unique(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("Keys must be unique.")
        return v


class SidebarPrefs(_Ordered):
    pinned: KeyList
    width: Annotated[int, Field(ge=SIDEBAR_MIN_PX, le=SIDEBAR_MAX_PX)] | None = None

    @field_validator("pinned")
    @classmethod
    def _unique_pinned(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("Keys must be unique.")
        return v


PanelSize = Literal["third", "half", "wide", "full"]
MAX_PAGES = 60
# Raw JSON budget, kept well under the table's 16 KiB `preferences_shape` check so an
# oversized layout is a clear 422 here, never a database error.
MAX_LAYOUT_CHARS = 12_000


class DashboardPrefs(_Ordered):
    """Control Center widgets: order, hidden, and a per-widget width (12-column grid)."""

    sizes: dict[Key, PanelSize] = Field(default_factory=dict, max_length=40)


class PagePrefs(_Strict):
    """Panels on one page: order (within each section), hidden and collapsed panels."""

    order: KeyList
    hidden: KeyList
    collapsed: KeyList

    @field_validator("order", "hidden", "collapsed")
    @classmethod
    def _unique(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("Keys must be unique.")
        return v


class UiPreferences(_Strict):
    version: Annotated[int, Field(ge=1, le=1)] = 1
    sidebar: SidebarPrefs = Field(default_factory=SidebarPrefs)
    topnav: _Ordered = Field(default_factory=_Ordered)
    dashboard: DashboardPrefs = Field(default_factory=DashboardPrefs)
    # Keyed by page (e.g. "crm-leads"); only pages the user changed are stored.
    pages: dict[Key, PagePrefs] = Field(default_factory=dict, max_length=MAX_PAGES)

    @model_validator(mode="after")
    def _bounded(self) -> UiPreferences:
        if len(self.model_dump_json()) > MAX_LAYOUT_CHARS:
            raise ValueError("Layout is too large. Reset a few pages and try again.")
        return self


class UiPreferencesOut(BaseModel):
    preferences: UiPreferences
    updated_at: datetime | None


def _load(principal: Principal) -> UiPreferencesOut:
    row = principal.db.get(UserUiPreferences, principal.user.id)
    if row is None:
        return UiPreferencesOut(preferences=UiPreferences(), updated_at=None)
    try:
        prefs = UiPreferences.model_validate(row.preferences)
    except ValueError:
        # Stored by an older/newer shape: fall back to defaults rather than failing the shell.
        prefs = UiPreferences()
    return UiPreferencesOut(preferences=prefs, updated_at=row.updated_at)


@router.get("", response_model=UiPreferencesOut)
def get_preferences(principal: Principal = Depends(get_principal)) -> UiPreferencesOut:
    return _load(principal)


@router.put("", response_model=UiPreferencesOut)
def put_preferences(
    body: UiPreferences,
    principal: Principal = Depends(require_csrf),
    limiter: RateLimiter = Depends(get_limiter),
) -> UiPreferencesOut:
    limiter.hit("ui_prefs_user", str(principal.user.id))
    data = body.model_dump(mode="json")
    stmt = insert(UserUiPreferences).values(user_id=principal.user.id, preferences=data)
    stmt = stmt.on_conflict_do_update(
        index_elements=[UserUiPreferences.user_id],
        set_={"preferences": data, "updated_at": func.now()},
    )
    principal.db.execute(stmt)
    principal.db.commit()
    return _load(principal)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def reset_preferences(principal: Principal = Depends(require_csrf)) -> Response:
    row = principal.db.get(UserUiPreferences, principal.user.id)
    if row is not None:
        principal.db.delete(row)
        principal.db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
