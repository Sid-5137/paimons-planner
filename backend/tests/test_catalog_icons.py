from pathlib import Path

from app.gamedata.catalog import Catalog

DATA = Path(__file__).resolve().parents[2] / "data"


def test_traveler_icon_depends_on_which_traveler():
    catalog = Catalog.load(DATA)
    assert catalog.character_icons("Traveler", "10000005")[0] == "UI_AvatarIcon_PlayerBoy"
    assert catalog.character_icons("Traveler", "10000007")[0] == "UI_AvatarIcon_PlayerGirl"
    assert catalog.character_icons("Diluc")[0] == "UI_AvatarIcon_Diluc"
    assert catalog.character_icons("Nobody") == (None, None)
