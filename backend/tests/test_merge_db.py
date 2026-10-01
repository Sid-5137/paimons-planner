"""scripts/merge_db.py: moving the friends' database into the owner's."""

import importlib.util
from datetime import datetime
from pathlib import Path

from sqlmodel import Session, select

from app.storage.db import make_engine
from app.storage.models import Account, HoyolabLink, Profile, RosterSnapshot, WishRecord

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "merge_db.py"
spec = importlib.util.spec_from_file_location("merge_db", SCRIPT)
merge_db = importlib.util.module_from_spec(spec)
spec.loader.exec_module(merge_db)


def wish(account_id: int, wid: str) -> WishRecord:
    return WishRecord(
        account_id=account_id,
        id=wid,
        gacha_type="301",
        time=datetime(2026, 9, 1),
        name="Diluc",
        item_type="Character",
        rank=5,
        source="api",
    )


def test_profiles_move_with_their_accounts_links_and_wishes(tmp_path):
    owner_db, friends_db = tmp_path / "planner.db", tmp_path / "hosted.db"
    with Session(make_engine(owner_db)) as s:
        s.add(Profile(id="local"))
        s.commit()
        s.add(Account(profile_id="local", uid="700000001"))  # takes account id 1
        s.commit()
        s.add(wish(1, "1800000000000000001"))
        s.commit()
    with Session(make_engine(friends_db)) as s:
        s.add(Profile(id="friend", key_hash="h"))
        s.add(
            HoyolabLink(
                profile_id="friend", hoyolab_id="42", method="helper", cookies_encrypted="x"
            )
        )
        s.commit()
        s.add(Account(profile_id="friend", uid="700000002", link_id=1))  # also account id 1
        s.commit()
        s.add(wish(1, "1800000000000000002"))
        s.add(RosterSnapshot(account_id=1, source="enka", data="{}"))
        s.commit()

    counts = merge_db.merge(friends_db, owner_db)
    assert counts["profile"] == 1 and counts["account"] == 1 and counts["wish"] == 1

    with Session(make_engine(owner_db)) as s:
        friend = s.exec(select(Account).where(Account.profile_id == "friend")).one()
        assert friend.id != 1  # renumbered, so it doesn't collide with the owner's account
        link = s.get(HoyolabLink, friend.link_id)
        assert link.profile_id == "friend" and link.hoyolab_id == "42"
        assert [
            w.id for w in s.exec(select(WishRecord).where(WishRecord.account_id == friend.id))
        ] == ["1800000000000000002"]
        assert s.get(RosterSnapshot, (friend.id, "enka")) is not None
        mine = s.exec(select(WishRecord).where(WishRecord.account_id == 1)).all()
        assert [w.id for w in mine] == ["1800000000000000001"]  # the owner's data is untouched

    assert merge_db.merge(friends_db, owner_db)["profile"] == 0  # running again adds nothing
