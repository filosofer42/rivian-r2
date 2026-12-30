"""The connection loop, against a stand-in for the Rivian client."""

import asyncio
import json

import pytest
from rivian.exceptions import RivianApiException, RivianUnauthenticated

from r2log import db as store
from r2log import feed as module
from r2log.tracker import Tracker


class Response:
    async def json(self):
        return {"data": {"currentUser": {"vehicles": [
            {"id": "other", "vehicle": {"model": "R1S"}},
            {"id": "mine", "name": "Skipper", "vehicle": {"model": "R2"}}]}}}


class Client:
    error = None
    ws_unauthenticated = False
    calls: list = []

    def __init__(self, **kwargs):
        self._ws_monitor = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        pass

    async def get_user_information(self):
        if self.error:
            raise self.error
        return Response()

    async def subscribe_for_parallax_messages(self, vehicle_id, callback, rvms, on_error):
        self.calls.append((vehicle_id, rvms))
        return lambda: None


@pytest.fixture
def feed(tmp_path, monkeypatch):
    session = tmp_path / "session.json"
    session.write_text(json.dumps({"user_session_token": "x"}))
    monkeypatch.setattr(module, "SESSION", session)
    monkeypatch.setattr(module, "Rivian", Client)
    monkeypatch.setattr(Client, "calls", [])
    return module.Feed(Tracker(store.connect(tmp_path / "t.db")))


def run_briefly(feed, monkeypatch, sleeps):
    """Run until the feed has slept `sleeps` times; returns the waits."""
    waits = []

    async def sleep(seconds):
        waits.append(seconds)
        if len(waits) >= sleeps:
            raise asyncio.CancelledError

    monkeypatch.setattr(module.asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(feed.run())
    return waits


def test_picks_the_r2_and_only_allowed_topics(feed, monkeypatch):
    run_briefly(feed, monkeypatch, 1)
    assert Client.calls == [("mine", module.TOPICS)]
    assert feed.status == "logging"


def test_refused_login_waits_for_a_new_one(feed, monkeypatch):
    """No retries with the refused session; resumes once a login replaces it."""
    monkeypatch.setattr(Client, "error", RivianUnauthenticated(401, {}))
    seen = []

    async def sleep(seconds):
        seen.append((feed.status, len(Client.calls)))
        if len(seen) == 3:
            Client.error = None
            module.SESSION.unlink()
            module.SESSION.write_text(json.dumps({"user_session_token": "new"}))
        if feed.status == "logging":
            raise asyncio.CancelledError

    monkeypatch.setattr(module.asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(feed.run())
    assert seen == [("needs_login", 0)] * 3 + [("logging", 1)]


def test_missing_login_is_reported(feed, monkeypatch):
    module.SESSION.unlink()
    run_briefly(feed, monkeypatch, 1)
    assert feed.status == "needs_login"


def test_errors_back_off(feed, monkeypatch):
    monkeypatch.setattr(Client, "error", RivianApiException("down"))
    assert run_briefly(feed, monkeypatch, 6) == [60, 120, 240, 480, 900, 900]
    assert feed.status == "reconnecting"


def test_picks_up_a_new_name_without_dropping_the_feed(feed, monkeypatch):
    client = Client()
    assert asyncio.run(module.find_vehicle(client))["name"] == "Skipper"

    class Done:
        def done(self): return False

    class Alive(Client):
        looks = 0

        def __init__(self, **_):
            self._ws_monitor = type("M", (), {"monitor": Done()})()

        async def get_user_information(self):
            Alive.looks += 1
            if Alive.looks == 3:
                raise RivianUnauthenticated("busy")
            answer = await Response().json()
            answer["data"]["currentUser"]["vehicles"][1]["name"] = f"Name {Alive.looks}"
            return type("R", (), {"json": lambda self: asyncio.sleep(0, answer)})()

    monkeypatch.setattr(module, "Rivian", Alive)
    monkeypatch.setattr(module, "RENAME_CHECK", -1)
    seen = []

    async def sleep(_):
        seen.append((feed.name, feed.status))
        if len(seen) == 4:
            raise asyncio.CancelledError

    real = asyncio.sleep
    monkeypatch.setattr(module.asyncio, "sleep", lambda s, *a: real(s, *a) if a else sleep(s))
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(feed.run())
    assert seen == [("Name 1", "logging"), ("Name 2", "logging"), ("Name 2", "logging"), ("Name 4", "logging")]
