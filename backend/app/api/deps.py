from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request
from sqlmodel import Session

from app.gamedata.catalog import Catalog
from app.settings import Settings, request_mode
from app.storage import repository as repo
from app.storage.db import get_session
from app.storage.models import Account, Profile

SessionDep = Annotated[Session, Depends(get_session)]


def get_catalog(request: Request) -> Catalog:
    return request.app.state.catalog


CatalogDep = Annotated[Catalog, Depends(get_catalog)]


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_mode(request: Request) -> str:
    """The mode for this request: "local" (the owner's address) or "hosted" (friends' site).

    `app.serve` marks each request with the address it arrived on; otherwise the setting.
    """
    return request_mode(request.scope, request.app.state.settings)


ModeDep = Annotated[str, Depends(get_mode)]


def get_profile(
    session: SessionDep, mode: ModeDep, x_profile_key: Annotated[str | None, Header()] = None
) -> Profile:
    if mode == "local":
        return repo.ensure_local_profile(session)
    if not x_profile_key:
        raise HTTPException(401, "Missing profile key.")
    profile = repo.profile_by_key(session, x_profile_key)
    if profile is None:
        raise HTTPException(401, "Unknown profile key.")
    return profile


ProfileDep = Annotated[Profile, Depends(get_profile)]


def get_account(uid: str, session: SessionDep, profile: ProfileDep) -> Account:
    account = repo.get_account(session, profile.id, uid)
    if account is None:
        raise HTTPException(404, "No wishes imported for this UID yet.")
    return account


AccountDep = Annotated[Account, Depends(get_account)]
