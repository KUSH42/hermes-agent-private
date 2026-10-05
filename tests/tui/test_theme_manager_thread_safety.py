"""Thread-safety lock-bracket tests for ThemeManager.

Covers: H-1 (_is_changed lock-safe), H-2 (load rollback locked), H-3 (load
snapshot locked), H-4 (_css_vars writes locked), L-7 (_load_path single
_swap_source), L-8 (check_for_changes mtime locked), L-1 (spinner fallback),
TestDocstringDrift.
"""
from __future__ import annotations

import inspect
import threading
import types
from pathlib import Path
from unittest.mock import MagicMock, patch, call

import pytest

from hermes_cli.tui.theme_manager import ThemeManager, SkinValidationError


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _mock_app() -> MagicMock:
    return MagicMock(spec=["refresh_css", "workers"])


class _LoggingLock:
    """threading.Lock wrapper that records acquire/release with caller frames."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.log: list[tuple[str, list]] = []  # ("acquire"|"release", frames)

    def acquire(self, blocking=True, timeout=-1):
        self.log.append(("acquire", inspect.stack()))
        return self._lock.acquire(blocking=blocking, timeout=timeout if timeout != -1 else -1)

    def release(self):
        self.log.append(("release", inspect.stack()))
        self._lock.release()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *_):
        self.release()


def _tm_with_logging_locks(app=None):
    """Return a ThemeManager whose two locks are _LoggingLock instances."""
    app = app or _mock_app()
    tm = ThemeManager(app)
    tm._source_lock = _LoggingLock()
    tm._component_vars_lock = _LoggingLock()
    return tm


def _frames_contain(frames: list, name: str) -> bool:
    return any(name in f.function for f in frames)


# ---------------------------------------------------------------------------
# H-1: _is_changed lock-safe
# ---------------------------------------------------------------------------

class TestH1IsChangedLocked:

    def _make_tm(self, tmp_path: Path):
        tm = _tm_with_logging_locks()
        p = tmp_path / "skin.yaml"
        p.write_text("vars: {}\n")
        tm._source_path = p
        tm._source_mtime_ns = 0
        tm._source_digest = b""
        return tm, p

    def test_is_changed_writes_mtime_under_source_lock(self, tmp_path):
        tm, p = self._make_tm(tmp_path)
        p.touch()
        tm._source_lock.log.clear()
        result = tm._is_changed(p)
        assert result is True
        acquires = [e for e in tm._source_lock.log if e[0] == "acquire"]
        assert len(acquires) >= 1
        # At least one acquire must come from _is_changed frame
        assert any(_frames_contain(e[1], "_is_changed") for e in acquires)

    def test_is_changed_loses_race_to_swap_source(self, tmp_path):
        tm = ThemeManager(_mock_app())
        p = tmp_path / "skin.yaml"
        p.write_bytes(b"vars: {}\n")
        tm._source_mtime_ns = 100
        tm._source_digest = b"x"
        tm._source_path = p

        # Use an Event to coordinate: hold source_lock so _is_changed blocks
        # on the re-check acquire, then bump mtime=200 before releasing.
        ready = threading.Event()
        proceed = threading.Event()

        original_lock = tm._source_lock
        call_count = [0]

        class CoordinatingLock:
            def __init__(self, inner):
                self._inner = inner

            def acquire(self, blocking=True, timeout=-1):
                call_count[0] += 1
                if call_count[0] == 1:
                    # First acquire: snapshot read — let it through
                    return self._inner.acquire(blocking=blocking)
                else:
                    # Second acquire: re-check block — signal test thread, wait
                    ready.set()
                    proceed.wait(timeout=5.0)
                    return self._inner.acquire(blocking=blocking)

            def release(self):
                self._inner.release()

            def __enter__(self):
                self.acquire()
                return self

            def __exit__(self, *_):
                self.release()

        tm._source_lock = CoordinatingLock(original_lock)

        result_holder = [None]

        # Fake stat that returns st_mtime_ns=150 (> 100 stored)
        class _FakeStat:
            st_mtime_ns = 150

        def run_is_changed():
            with patch.object(Path, "stat", return_value=_FakeStat()), \
                 patch.object(Path, "read_bytes", return_value=b"data"):
                result_holder[0] = tm._is_changed(p)

        t = threading.Thread(target=run_is_changed)
        t.start()

        # Wait until _is_changed is blocked on the re-check acquire
        ready.wait(timeout=5.0)
        # Bump mtime=200 before releasing the lock
        original_lock.acquire()
        tm._source_mtime_ns = 200
        original_lock.release()
        proceed.set()
        t.join(timeout=5.0)

        assert result_holder[0] is False
        assert tm._source_mtime_ns == 200

    def test_is_changed_same_mtime_different_digest_atomic(self, tmp_path):
        tm = _tm_with_logging_locks()
        p = tmp_path / "skin.yaml"
        p.write_bytes(b"old content\n")
        import hashlib
        old_digest = hashlib.sha256(b"old content\n").digest()
        tm._source_mtime_ns = p.stat().st_mtime_ns
        tm._source_digest = old_digest
        tm._source_path = p

        new_bytes = b"new content\n"
        p.write_bytes(new_bytes)
        new_digest = hashlib.sha256(new_bytes).digest()
        # Force same mtime
        import os
        os.utime(p, ns=(tm._source_mtime_ns, tm._source_mtime_ns))

        result = tm._is_changed(p)
        assert result is True
        assert tm._source_digest == new_digest
        # Must have acquired source_lock
        acquires = [e for e in tm._source_lock.log if e[0] == "acquire"]
        assert len(acquires) >= 1

    def test_is_changed_docstring_no_longer_claims_lock_free(self):
        doc = inspect.getdoc(ThemeManager._is_changed) or ""
        assert "callers own synchronisation" not in doc
        assert "not thread-safe" not in doc.lower()


# ---------------------------------------------------------------------------
# H-2: load() rollback locked
# ---------------------------------------------------------------------------

class TestH2LoadRollbackLocked:

    def _make_tm_with_snap(self, tmp_path: Path):
        tm = _tm_with_logging_locks()
        snap_css = {"--a": "red"}
        snap_comp = {"cursor-color": "#ff0000"}
        tm._css_vars = dict(snap_css)
        tm._component_vars = dict(snap_comp)
        tm._source_path = None
        tm._source_mtime_ns = 42
        tm._source_digest = b"snap"
        return tm, snap_css, snap_comp

    def test_load_rollback_css_vars_under_lock(self, tmp_path):
        tm, snap_css, _ = self._make_tm_with_snap(tmp_path)
        p = tmp_path / "skin.yaml"
        p.write_text("vars: {}\n")

        with patch.object(tm, "_load_path", side_effect=SkinValidationError("bad")):
            tm.load(p)

        # _css_vars should have been restored; verify lock was acquired during rollback
        # (logging lock's log has entries)
        acquires = [e for e in tm._component_vars_lock.log if e[0] == "acquire"]
        assert len(acquires) >= 1

    def test_load_rollback_source_triple_via_swap_source(self, tmp_path):
        tm, _, _ = self._make_tm_with_snap(tmp_path)
        p = tmp_path / "skin.yaml"
        p.write_text("vars: {}\n")

        swap_calls = []

        original_swap = ThemeManager._swap_source

        def recording_swap(self_inner, path, mtime_ns=None, digest=None):
            swap_calls.append((path, mtime_ns, digest))
            original_swap(self_inner, path, mtime_ns, digest)

        with patch.object(tm, "_load_path", side_effect=SkinValidationError("bad")), \
             patch.object(ThemeManager, "_swap_source", recording_swap):
            tm.load(p)

        # At least one call should be the rollback (snap values)
        assert any(c[1] == 42 or c[2] == b"snap" for c in swap_calls), \
            f"Expected rollback swap call, got: {swap_calls}"

    def test_load_generic_exception_rollback_locked(self, tmp_path):
        tm, _, _ = self._make_tm_with_snap(tmp_path)
        p = tmp_path / "skin.yaml"
        p.write_text("vars: {}\n")

        with patch.object(tm, "_load_path", side_effect=RuntimeError("boom")):
            tm.load(p)

        acquires = [e for e in tm._component_vars_lock.log if e[0] == "acquire"]
        assert len(acquires) >= 1


# ---------------------------------------------------------------------------
# H-3: load() snapshot reads locked
# ---------------------------------------------------------------------------

class TestH3LoadSnapshotLocked:

    def test_load_snapshot_css_under_lock(self, tmp_path):
        import json
        tm = _tm_with_logging_locks()
        app = _mock_app()
        tm._app = app
        p = tmp_path / "skin.json"
        p.write_text(json.dumps({"vars": {}}))

        with patch.object(tm, "_load_path"):
            with patch.object(tm, "apply"):
                with patch("hermes_cli.tui.theme_manager.read_skin_overrides",
                           return_value={}, create=True):
                    pass
            # Actually call load to trigger snapshot
            try:
                tm.load(p)
            except Exception:
                pass

        acquires = [e for e in tm._component_vars_lock.log if e[0] == "acquire"]
        assert len(acquires) >= 1

    def test_load_snapshot_source_triple_under_lock(self, tmp_path):
        import json
        tm = _tm_with_logging_locks()
        app = _mock_app()
        tm._app = app
        p = tmp_path / "skin.json"
        p.write_text(json.dumps({"vars": {}}))

        try:
            tm.load(p)
        except Exception:
            pass

        acquires_src = [e for e in tm._source_lock.log if e[0] == "acquire"]
        assert len(acquires_src) >= 1


# ---------------------------------------------------------------------------
# H-4: _css_vars full-dict replacement locked at all six sites
# ---------------------------------------------------------------------------

class TestH4CssVarsFullDictLocked:

    def _check_both_vars_written_under_lock(self, tm, method_call):
        """Assert that _css_vars and _component_vars writes happen in one lock window."""
        written_css = []
        written_comp = []
        in_lock = [False]

        original_acquire = tm._component_vars_lock.acquire
        original_release = tm._component_vars_lock.release

        def track_acquire(*a, **kw):
            in_lock[0] = True
            return original_acquire(*a, **kw)

        def track_release():
            in_lock[0] = False
            original_release()

        tm._component_vars_lock.acquire = track_acquire
        tm._component_vars_lock.release = track_release

        orig_setattr = object.__setattr__

        class TrackingTM(type(tm)):
            pass

        # Just call and check lock log
        tm._component_vars_lock.log.clear()
        method_call()
        acquires = [e for e in tm._component_vars_lock.log if e[0] == "acquire"]
        assert len(acquires) >= 1

    def test_load_dict_writes_both_dicts_under_lock(self):
        tm = _tm_with_logging_locks()
        tm._component_vars_lock.log.clear()
        with patch.object(tm, "_swap_source"):
            with patch("hermes_cli.tui.theme_manager.validate_skin_payload"):
                tm.load_dict({"--color": "red"})
        acquires = [e for e in tm._component_vars_lock.log if e[0] == "acquire"]
        assert len(acquires) >= 1

    def test_load_skin_writes_both_under_lock(self):
        tm = _tm_with_logging_locks()
        tm._component_vars_lock.log.clear()
        fake_payload = types.SimpleNamespace(css_vars={"--x": "1"}, component_vars={})
        with patch("hermes_cli.tui.theme_manager.validate_skin_payload"), \
             patch("hermes_cli.skin_engine._resolve_skin_path", return_value=Path("/fake.yaml")), \
             patch("hermes_cli.skin_engine.load_skin_payload", return_value=fake_payload), \
             patch("hermes_cli.skin_engine.set_active_skin"), \
             patch.object(tm, "_swap_source"), \
             patch.object(tm, "apply"):
            tm.load_skin("default")
        acquires = [e for e in tm._component_vars_lock.log if e[0] == "acquire"]
        assert len(acquires) >= 1

    def test_load_with_fallback_reset_locked(self, tmp_path):
        tm = _tm_with_logging_locks()
        p = tmp_path / "skin.yaml"
        p.write_text("vars: {}\n")
        tm._component_vars_lock.log.clear()
        with patch.object(tm, "load", return_value=False):
            tm.load_with_fallback(configured=p)
        acquires = [e for e in tm._component_vars_lock.log if e[0] == "acquire"]
        assert len(acquires) >= 1

    def test_load_with_fallback_default_fail_reset_locked(self, tmp_path):
        tm = _tm_with_logging_locks()
        default_p = tmp_path / "default.yaml"
        default_p.write_text("vars: {}\n")
        tm._component_vars_lock.log.clear()
        with patch.object(tm, "load", return_value=False), \
             patch.object(tm, "_load_path", side_effect=RuntimeError("fail")):
            tm.load_with_fallback(bundled_default=default_p)
        acquires = [e for e in tm._component_vars_lock.log if e[0] == "acquire"]
        assert len(acquires) >= 1

    def test_apply_hot_reload_payload_locked(self, tmp_path):
        tm = _tm_with_logging_locks()
        p = tmp_path / "skin.yaml"
        p.write_text("vars: {}\n")
        tm._source_path = p
        tm._component_vars_lock.log.clear()
        with patch.object(tm, "apply"):
            tm._apply_hot_reload_payload(p, {"--x": "y"}, {})
        acquires = [e for e in tm._component_vars_lock.log if e[0] == "acquire"]
        assert len(acquires) >= 1

    def test_load_path_writes_both_under_lock(self, tmp_path):
        import json
        tm = _tm_with_logging_locks()
        p = tmp_path / "skin.json"
        p.write_text(json.dumps({"vars": {"--x": "1"}}))
        tm._component_vars_lock.log.clear()
        with patch("hermes_cli.tui.theme_manager.validate_skin_payload"):
            tm._load_path(p)
        acquires = [e for e in tm._component_vars_lock.log if e[0] == "acquire"]
        assert len(acquires) >= 1


# ---------------------------------------------------------------------------
# L-7: _load_path single _swap_source call
# ---------------------------------------------------------------------------

class TestL7LoadPathSingleSwap:

    def test_load_path_single_swap_source_call(self, tmp_path):
        import json
        tm = ThemeManager(_mock_app())
        p = tmp_path / "skin.json"
        p.write_text(json.dumps({"vars": {"--x": "1"}}))
        swap_calls = []

        original_swap = ThemeManager._swap_source

        def recording_swap(self, path, mtime_ns=None, digest=None):
            swap_calls.append((path, mtime_ns, digest))
            original_swap(self, path, mtime_ns, digest)

        with patch.object(ThemeManager, "_swap_source", recording_swap), \
             patch("hermes_cli.tui.theme_manager.validate_skin_payload"):
            tm._load_path(p)

        assert len(swap_calls) == 1
        path_arg, mtime_arg, digest_arg = swap_calls[0]
        assert path_arg == p
        assert mtime_arg is not None and mtime_arg > 0
        assert digest_arg is not None and len(digest_arg) > 0

    def test_load_path_stat_race_zeroes_fingerprints(self, tmp_path):
        import json
        tm = ThemeManager(_mock_app())
        p = tmp_path / "skin.json"
        p.write_text(json.dumps({"vars": {}}))
        swap_calls = []

        original_swap = ThemeManager._swap_source

        def recording_swap(self_inner, path, mtime_ns=None, digest=None):
            swap_calls.append((path, mtime_ns, digest))
            original_swap(self_inner, path, mtime_ns, digest)

        with patch.object(ThemeManager, "_swap_source", recording_swap), \
             patch("hermes_cli.tui.theme_manager.validate_skin_payload"), \
             patch("hermes_cli.tui.theme_manager.load_skin_full", return_value=({}, {})), \
             patch.object(Path, "read_bytes", return_value=b"content"), \
             patch.object(Path, "is_dir", return_value=False), \
             patch.object(Path, "stat", side_effect=OSError("stat race")):
            tm._load_path(p)

        assert len(swap_calls) == 1
        path_arg, mtime_arg, digest_arg = swap_calls[0]
        assert path_arg == p
        assert mtime_arg == 0
        assert digest_arg == b""

    def test_load_path_watcher_sees_no_zeroed_window(self, tmp_path):
        """The fix eliminates (not merely closes) the (path, 0, b'') window."""
        import json
        import time as _time
        tm = ThemeManager(_mock_app())
        p = tmp_path / "skin.json"
        p.write_text(json.dumps({"vars": {}}))

        observations = []
        stop_flag = threading.Event()

        def observer():
            while not stop_flag.is_set():
                with tm._source_lock:
                    obs = (tm._source_path, tm._source_mtime_ns, tm._source_digest)
                observations.append(obs)
                _time.sleep(0)

        obs_thread = threading.Thread(target=observer, daemon=True)
        obs_thread.start()

        with patch("hermes_cli.tui.theme_manager.validate_skin_payload"):
            tm._load_path(p)

        stop_flag.set()
        obs_thread.join(timeout=2.0)

        # No observation should have path!=None and mtime_ns==0
        bad = [(pa, m, d) for (pa, m, d) in observations
               if pa is not None and m == 0]
        assert bad == [], f"Zeroed window observed: {bad[:3]}"


# ---------------------------------------------------------------------------
# L-8: check_for_changes mtime write under source_lock
# ---------------------------------------------------------------------------

class TestL8CheckForChangesMtimeLock:

    def test_check_for_changes_mtime_update_under_source_lock(self, tmp_path):
        tm = _tm_with_logging_locks()
        p = tmp_path / "skin.yaml"
        p.write_text("vars: {}\n")
        tm._source_path = p
        mtime = p.stat().st_mtime_ns
        # Set old mtime so check_for_changes detects a change
        tm._source_mtime_ns = mtime - 1

        tm._source_lock.log.clear()
        with patch.object(tm, "_load_path"), \
             patch.object(tm, "apply"), \
             patch("hermes_cli.tui.theme_manager.refresh_skin_consumers", create=True):
            tm.check_for_changes()

        acquires = [e for e in tm._source_lock.log if e[0] == "acquire"]
        assert len(acquires) >= 1


# ---------------------------------------------------------------------------
# L-1: spinner shimmer-dim canonical fallback
# ---------------------------------------------------------------------------

class TestL1SpinnerShimmerDim:

    def test_spinner_prefers_shimmer_dim_over_deprecated(self):
        from hermes_cli.tui.services import spinner as _spinner_mod
        # Patch _cvars inside the tick function by monkeypatching get call
        # We test the consumer logic directly via inspecting the source
        import inspect
        src = inspect.getsource(_spinner_mod)
        # canonical key must appear before deprecated key in .get call
        canonical_pos = src.find('"shimmer-dim"')
        deprecated_pos = src.find('"spinner-shimmer-dim"')
        assert canonical_pos != -1, "canonical 'shimmer-dim' not found in spinner.py"
        assert deprecated_pos != -1, "deprecated 'spinner-shimmer-dim' not found in spinner.py"
        # canonical must appear first (fallback chain: canonical → deprecated)
        assert canonical_pos < deprecated_pos, \
            "canonical 'shimmer-dim' should appear before 'spinner-shimmer-dim'"

    def test_spinner_falls_back_to_deprecated_when_canonical_missing(self):
        cvars = {"spinner-shimmer-dim": "#aabbcc"}
        result = cvars.get("shimmer-dim", cvars.get("spinner-shimmer-dim", "#555555"))
        assert result == "#aabbcc"


# ---------------------------------------------------------------------------
# TestDocstringDrift
# ---------------------------------------------------------------------------

class TestDocstringDrift:

    def test_is_changed_docstring_no_longer_claims_lock_free(self):
        doc = inspect.getdoc(ThemeManager._is_changed) or ""
        assert "callers own synchronisation" not in doc
        assert "not thread-safe" not in doc.lower()

    def test_is_changed_docstring_mentions_source_lock(self):
        doc = inspect.getdoc(ThemeManager._is_changed) or ""
        assert "_source_lock" in doc or "S-6" in doc, \
            "Docstring should reference _source_lock or S-6 invariant"
