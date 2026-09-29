import asyncio
import logging
from datetime import datetime

import httpx
import pytest
from fake_hoyo import SENTINEL_AUTHKEY, UID, FakeHoyo, make_records, page_url

from app.security import install_log_redaction, redact
from app.sources.common import SourceError
from app.sources.gacha_log import CN_API, GLOBAL_API, GachaLogClient, Throttle, parse_wish_url


def run(coro):
    return asyncio.run(coro)


def client_for(fake: FakeHoyo) -> GachaLogClient:
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    return GachaLogClient(http, Throttle(0), rate_limit_backoff=(0, 0), network_retries=1)


def test_parse_page_url_keeps_authkey_exactly():
    url = parse_wish_url("some text " + page_url() + " more text")
    assert url.api == GLOBAL_API
    assert url.params["authkey"] == SENTINEL_AUTHKEY
    assert "lang" not in url.params and "gacha_type" not in url.params
    assert SENTINEL_AUTHKEY not in repr(url)


def test_parse_raw_plus_is_not_turned_into_a_space():
    url = parse_wish_url(
        f"https://x.hoyoverse.com/a?authkey={SENTINEL_AUTHKEY}&game_biz=hk4e_global"
    )
    assert url.params["authkey"] == SENTINEL_AUTHKEY


def test_parse_cn_url():
    url = parse_wish_url(
        "https://webstatic.mihoyo.com/hk4e/event/e20190909gacha-v3/index.html?authkey=abc"
    )
    assert url.api == CN_API


@pytest.mark.parametrize("text", ["", "hello", "https://example.com/?foo=bar"])
def test_parse_rejects_non_wish_urls(text):
    with pytest.raises(SourceError) as err:
        parse_wish_url(text)
    assert err.value.code == "bad_url"


def _fake() -> FakeHoyo:
    start = datetime(2026, 9, 1)
    return FakeHoyo(
        {
            "301": make_records("301", 45, 1_800_000_000_000_000_000, start, {40: "Diluc"}),
            "400": make_records("400", 10, 1_800_000_000_000_001_000, start, {}),
            "302": make_records("302", 25, 1_800_000_000_000_002_000, start, {}),
        }
    )


def test_fetch_all_pages_and_groups_400_under_301():
    fake = _fake()
    uid, region, wishes = run(
        client_for(fake).fetch_all(parse_wish_url(page_url()), lambda u: set())
    )
    assert uid == UID and region == "os_asia"
    assert len(wishes) == 45 + 10 + 25
    assert {w.gacha_type for w in wishes} == {"301", "400", "302"}
    assert all(c["lang"] == "en-us" and c["size"] == "20" for c in fake.calls)
    # 301+400: 55 records → pages of 20, 20, 15.
    assert [c["end_id"] for c in fake.calls if c["gacha_type"] == "301"][0] == "0"


def test_incremental_import_stops_at_known_id():
    fake = _fake()
    client = client_for(fake)
    url = parse_wish_url(page_url())
    _, _, first = run(client.fetch_all(url, lambda u: set()))
    fake.calls.clear()
    known = {w.id for w in first}
    _, _, second = run(client.fetch_all(url, lambda u: known))
    assert second == []
    assert len(fake.calls) == 5  # one page per banner type, then stop


def test_rate_limit_is_retried():
    fake = _fake()
    fake.fail_with = [-110, -110]
    _, _, wishes = run(client_for(fake).fetch_all(parse_wish_url(page_url()), lambda u: set()))
    assert len(wishes) == 80


def test_expired_link_gives_a_friendly_error():
    fake = _fake()
    fake.fail_with = [-101]
    with pytest.raises(SourceError) as err:
        run(client_for(fake).fetch_all(parse_wish_url(page_url()), lambda u: set()))
    assert err.value.code == "authkey_expired"
    assert "expired" in err.value.message


def test_network_errors_never_expose_the_authkey(caplog):
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot connect to {request.url}")

    client = GachaLogClient(
        httpx.AsyncClient(transport=httpx.MockTransport(boom)), Throttle(0), network_retries=0
    )
    with pytest.raises(SourceError) as err:
        run(client.fetch_all(parse_wish_url(page_url()), lambda u: set()))
    text = f"{err.value} {err.value.__cause__!r} {err.value.__cause__}"
    assert "SeNtInEl" not in text


def test_log_redaction_filter(caplog):
    install_log_redaction()
    logger = logging.getLogger("uvicorn.error")
    with caplog.at_level(logging.INFO):
        logger.warning("GET %s", page_url())
        logging.getLogger("app.test").error("oops authkey=%s&x=1", SENTINEL_AUTHKEY)
    assert "SeNtInEl" not in caplog.text
    assert "authkey=***" in caplog.text
    assert redact("ltoken_v2=abc; ltuid_v2=123") == "ltoken_v2=***; ltuid_v2=***"
