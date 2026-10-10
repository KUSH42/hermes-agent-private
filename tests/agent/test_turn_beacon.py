"""The idle watcher stops a paid pod only when no beacon exists, so the beacon
must exist exactly while a turn runs, including when the turn raises."""

import pytest

from agent import turn_beacon as tb


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setattr(tb, "get_hermes_home", lambda: tmp_path)


def test_beacon_exists_only_during_turn():
    # Watcher must see "busy" mid-turn and "idle" right after.
    assert not list(tb.beacon_dir().glob("*"))
    with tb.turn_beacon():
        assert len(list(tb.beacon_dir().glob("*"))) == 1
    assert not list(tb.beacon_dir().glob("*"))


def test_beacon_removed_when_turn_raises():
    # A crashed turn must not keep the pod alive forever.
    with pytest.raises(RuntimeError):
        with tb.turn_beacon():
            raise RuntimeError("boom")
    assert not list(tb.beacon_dir().glob("*"))


def test_nested_turns_get_separate_beacons():
    # Sub-agents run turns inside a turn; the inner exit must not clear the outer.
    with tb.turn_beacon():
        with tb.turn_beacon():
            assert len(list(tb.beacon_dir().glob("*"))) == 2
        assert len(list(tb.beacon_dir().glob("*"))) == 1
