"""Keep startup playback at producer speed and preserve complete cached effects."""
from contextlib import contextmanager
from dataclasses import replace
import logging
import math
import random
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

import cli as cli_mod
from tests.tui.test_tte_cache import _make_cfg, _make_cli_instance, _make_mock_app


@pytest.fixture(autouse=True)
def _ready_events(monkeypatch):
    from hermes_cli.tui.widgets import OUTPUT_PANEL_WIDTH_READY, STARTUP_BANNER_READY
    monkeypatch.delenv("HERMES_REDUCED_MOTION", raising=False)
    cli_mod._reset_for_tests()
    STARTUP_BANNER_READY.set()
    OUTPUT_PANEL_WIDTH_READY.set()
    yield
    STARTUP_BANNER_READY.clear()
    OUTPUT_PANEL_WIDTH_READY.clear()


def _config():
    return {"display": {
        "startup_text_effect": {"enabled": True, "effect": "beams", "fps": 60},
        "startup_logo_text_effect": {
            "enabled": True, "effect": "highlight", "fps": 30,
        },
    }}


@contextmanager
def _skin(tte=None):
    skin = MagicMock()
    skin.get_startup_tte.return_value = tte or {}
    skin.get_logo_startup_tte.return_value = {}
    skin.get_color.side_effect = lambda key, fallback: fallback
    with patch.multiple("hermes_cli.skin_engine", get_active_skin=lambda: skin,
                        get_active_skin_name=lambda: "synthetic"):
        yield


def _instance():
    app = _make_mock_app()
    obj = _make_cli_instance(cli_mod, app)
    for name in ("_play_startup_text_effect", "_get_startup_text_effect_config",
                 "_get_startup_logo_tte_config", "_prelaunch_pre_produce_tte_frames"):
        setattr(obj, name, getattr(cli_mod.HermesCLI, name).__get__(obj))
    obj.config = _config()
    obj._use_compact_banner.return_value = False
    obj._prelaunch_banner_thread = None
    obj._prelaunch_tte_state = None
    obj._prelaunch_logo_frames = None
    obj._hero_ansi_with_stops_at.return_value = "\033[0mhero\033[0m"
    return obj, app


def _join_workers():
    for names in (("hermes-tte-producer", "hermes-logo-tte"),
                  ("hermes-tte-cache-writer", "hermes-logo-tte-cache")):
        for worker in threading.enumerate():
            if worker.name in names:
                worker.join(timeout=2.0)
                assert not worker.is_alive(), worker.name


@contextmanager
def _playback(obj, app, iterator, cached=None):
    save = MagicMock()
    with (patch.object(cli_mod, "_hermes_app", app), _skin(),
          patch("hermes_cli.banner.resolve_banner_hero_assets", return_value=("", "hero text")),
          patch("hermes_cli.banner.resolve_banner_logo_assets", return_value=("", "logo text")),
          patch("hermes_cli.tui.tte_runner.iter_frames", side_effect=iterator) as frames,
          patch("hermes_cli.tui._tte_cache.load_tte_frames", return_value=cached),
          patch("hermes_cli.tui._tte_cache.save_tte_frames", save),
          patch("hermes_cli.tui._tte_cache.gc_tte_cache")):
        yield save, frames
        _join_workers()


class TestStt1StartupRate:
    def test_stt1_resolver_rate_equals_playback_rate(self):
        """Cached playback must preserve the live Hermes effect speed."""
        from hermes_cli.skin_engine import get_active_skin_name, set_active_skin
        previous = get_active_skin_name()
        try:
            set_active_skin("hermes")
            cfg = cli_mod.HermesCLI._get_startup_text_effect_config(SimpleNamespace(config=_config()))
            assert cfg.fps == cfg.params["_frame_rate"] == 60
        finally:
            set_active_skin(previous)

    def test_stt1_resolver_clamps_rate_to_textual_max_fps(self, caplog):
        """A generation rate above the display limit would slow cached playback."""
        obj, _ = _instance()
        with _skin({"effect": "beams", "fps": 240}), caplog.at_level(logging.WARNING, logger="cli"):
            for _ in range(2):
                cfg = obj._get_startup_text_effect_config()
                assert cfg.fps == cfg.params["_frame_rate"] == 60
        assert caplog.text.count("exceeds Textual MAX_FPS") == 1

    @pytest.mark.parametrize("value, warns", [(90, True), ("bad", True), ("30", False)])
    def test_stt1_resolver_overrides_conflicting_frame_rate_with_warning(self, caplog, value, warns):
        """Warn once when a skin override has no effect on startup timing."""
        obj, _ = _instance()
        with _skin({"effect": "beams", "fps": 30, "params": {"_frame_rate": value}}):
            with caplog.at_level(logging.WARNING, logger="cli"):
                for _ in range(2):
                    cfg = obj._get_startup_text_effect_config()
                    assert cfg.fps == cfg.params["_frame_rate"] == 30
        assert caplog.text.count("ignored; startup rate") == int(warns)

    def test_stt1_playback_interval_and_hero_producer_share_rate(self):
        """The producer and timer must run the hero at equal speed."""
        obj, app = _instance()
        timers = []
        original_interval = app.set_interval.side_effect

        def keep_timer(interval, callback):
            timer = original_interval(interval, callback)
            timers.append(timer)
            return timer

        app.set_interval.side_effect = keep_timer
        with _playback(obj, app, lambda *a, **kw: iter(["frame"] * 4)) as (_, frames):
            assert obj._play_startup_text_effect(tui=True)
        hero = next(c for c in frames.call_args_list if c.args[0] == "beams")
        assert hero.kwargs["params"]["_frame_rate"] == 60
        assert app.set_interval.call_args.args[0] == 1 / 60
        assert timers[0]._skip is False, "Late deadlines must retain startup frames at the configured rate"

    def test_stt1_logo_producer_uses_hero_rate(self):
        """The logo shares hero frame indices, so it must share the rate."""
        obj, app = _instance()
        with _playback(obj, app, lambda *a, **kw: iter(["frame"] * 4)) as (_, frames):
            assert obj._play_startup_text_effect(tui=True)
        logo = next(c for c in frames.call_args_list if c.args[0] == "highlight")
        assert logo.kwargs["params"]["_frame_rate"] == 60

    def test_stt1_prelaunch_logo_params_match_play_params(self):
        """Equal params let playback reuse prelaunch logo frames."""
        obj, app = _instance()
        with _playback(obj, app, lambda *a, **kw: iter(["frame"] * 10)):
            obj._prelaunch_pre_produce_tte_frames("hero text")
            params = obj._prelaunch_logo_frames[2]
            with patch.object(obj, "_play_tte_in_output_panel", wraps=obj._play_tte_in_output_panel) as play:
                assert obj._play_startup_text_effect(tui=True)
            assert params == play.call_args.kwargs["logo_cfg"].params
            assert params["_frame_rate"] == 60

    def test_stt1_non_tui_run_effect_uses_startup_rate(self):
        """Both startup paths must preserve the configured effect speed."""
        obj, _ = _instance()
        with (_skin(), patch("hermes_cli.banner.resolve_banner_hero_assets", return_value=("", "hero")),
              patch("hermes_cli.tui.tte_runner.run_effect", return_value=True) as run):
            assert obj._play_startup_text_effect(tui=False)
        assert run.call_args.kwargs["params"]["_frame_rate"] == 60


class TestStt2CutRuns:
    def _run(self, caplog, count=20, jump=None, logo=False, cached=None, max_frames=360):
        obj, app = _instance()
        offset = [0.0]
        real_time = time
        fake_time = SimpleNamespace(**{name: getattr(time, name) for name in dir(time)})
        fake_time.monotonic = lambda: real_time.monotonic() + offset[0]

        def iterator(effect, text, params=None):
            target = "highlight" if logo else "beams"
            for i in range(count if effect == target else 20):
                yield f"frame {i}"
                if jump is not None and effect == target and i == jump[0]:
                    offset[0] += jump[1]

        cfg = _make_cfg(cli_mod, max_frames=max_frames)
        logo_cfg = replace(cfg, effect_name="highlight", max_frames=100,
                           max_wall_s=1.0 if jump else 30.0) if logo else None
        with caplog.at_level(logging.INFO, logger="cli"), patch.object(cli_mod, "time", fake_time):
            with _playback(obj, app, iterator, cached=cached) as (save, _):
                assert obj._play_tte_in_output_panel(cfg, "hero text", logo_cfg=logo_cfg)
            return save

    def test_stt2_max_frames_cut_warns_and_caches(self, caplog):
        """A deterministic frame cap remains cacheable and reports truncation."""
        save = self._run(caplog, count=400)
        assert caplog.text.count("stopped by max_frames after 360 frames") == 1
        assert len(save.call_args.args[1]) == 360

    def test_stt2_wall_clock_cut_warns_and_skips_cache(self, caplog):
        """A load-dependent cut must not become the permanent cached run."""
        save = self._run(caplog, count=100, jump=(50, 31.0))
        assert "TTE: effect=beams stopped by max_wall_s" in caplog.text
        save.assert_not_called()

    def test_stt2_exhausted_run_caches_and_logs_playback_done(self, caplog):
        """Completion diagnostics must include effect and post-fade frames."""
        save = self._run(caplog)
        assert len(save.call_args.args[1]) == 20
        assert "stopped by" not in caplog.text
        assert "playback done frames=33" in caplog.text
        assert "fps=30 stop=exhausted" in caplog.text

    def test_stt2_cache_hit_reports_cache_stop_reason(self, caplog):
        """A cached run must not claim live generator completion."""
        save = self._run(caplog, cached=["frame"] * 20)
        assert "stop=cache" in caplog.text
        assert "stopped by" not in caplog.text
        save.assert_not_called()

    def test_stt2_logo_wall_clock_cut_skips_cache(self, caplog):
        """A load-dependent logo cut must not persist in the cache."""
        save = self._run(caplog, count=50, jump=(10, 2.0), logo=True)
        assert "Logo TTE: effect=highlight stopped by max_wall_s" in caplog.text
        assert not any(c.args[0].startswith("logo-") for c in save.call_args_list)

    def test_stt2_logo_max_frames_cut_warns(self, caplog):
        """A frame-capped logo must report truncation and remain cacheable."""
        save = self._run(caplog, count=150, logo=True)
        assert "Logo TTE: effect=highlight stopped by max_frames after 100 frames" in caplog.text
        assert sum(c.args[0].startswith("logo-") for c in save.call_args_list) == 1


_KNOWN_STARTUP_OVERRUN = frozenset({
    "ares", "catppuccin", "poseidon", "sisyphus", "slate", "solarized-dark", "tokyo-night",
})


def _startup_budget(cfg):
    return min(cfg.max_frames, math.floor(0.85 * cfg.max_wall_s * cfg.fps))


def _count_startup_ticks(skin_name, seed):
    from hermes_cli.banner import resolve_banner_hero_assets
    from hermes_cli.skin_engine import get_active_skin_name, set_active_skin
    from hermes_cli.tui.tte_runner import iter_frames
    from terminaltexteffects.effects import effect_matrix, effect_thunderstorm
    previous = get_active_skin_name()
    state = random.getstate()
    ticks = 0
    try:
        set_active_skin(skin_name)
        cfg = cli_mod.HermesCLI._get_startup_text_effect_config(SimpleNamespace(config=_config()))
        _, hero = resolve_banner_hero_assets()
        hero = cli_mod._pad_tte_input_uniform_width(cli_mod._sanitize_startup_hero_text(hero))
        clock = SimpleNamespace(time=lambda: ticks / cfg.fps, monotonic=lambda: ticks / cfg.fps)
        random.seed(seed)
        with (patch("terminaltexteffects.engine.terminal.Terminal.enforce_framerate"),
              patch.object(effect_matrix, "time", clock), patch.object(effect_thunderstorm, "time", clock)):
            for _ in iter_frames(cfg.effect_name, hero, params=cfg.params):
                ticks += 1
                if ticks > _startup_budget(cfg):
                    break
        return ticks
    finally:
        set_active_skin(previous)
        random.setstate(state)


class TestStt3EffectFitsLimits:
    def test_stt3_hermes_startup_effect_completes_within_budget(self):
        """Hermes must reach its final redraw before startup cuts the effect."""
        for seed in range(5):
            assert 300 <= _count_startup_ticks("hermes", seed) <= 357

    def test_stt3_bundled_skin_overruns_match_known_set(self):
        """Block new overruns and require removal of fixed skins from the known set."""
        from hermes_cli.skin_engine import BUNDLED_SKIN_NAMES, get_active_skin_name, set_active_skin
        previous = get_active_skin_name()
        overruns = set()
        try:
            for name in BUNDLED_SKIN_NAMES:
                set_active_skin(name)
                cfg = cli_mod.HermesCLI._get_startup_text_effect_config(SimpleNamespace(config=_config()))
                if any(_count_startup_ticks(name, seed) > _startup_budget(cfg) for seed in range(5)):
                    overruns.add(name)
        finally:
            set_active_skin(previous)
        assert overruns == _KNOWN_STARTUP_OVERRUN
