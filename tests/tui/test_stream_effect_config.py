"""Skin stream effects must survive the DESIGN.md format migration."""

import logging
from pathlib import Path
from unittest.mock import patch

import pytest

from hermes_cli.tui.widgets._stream_effect import _stream_effect_cfg


@pytest.mark.parametrize("suffix", [".yaml", "/DESIGN.md"])
@pytest.mark.parametrize("extension", [False, True])
def test_skin_override_survives_markdown_body(tmp_path, suffix, extension, caplog):
    """Skin overrides must work with Markdown bodies and legacy YAML files."""
    path = tmp_path / ("skin" + suffix)
    path.parent.mkdir(exist_ok=True)
    effect = "stream_effect:\n  enabled: decrypt\n  length: 23\n  cascade_ticks: 4\n"
    if extension:
        effect = "stream_effect: flash\nx-hermes:\n" + "\n".join(
            "  " + line for line in effect.splitlines()
        ) + "\n"
    content = "name: synthetic-skin\n" + effect
    if path.name == "DESIGN.md":
        content = "---\n" + content + "---\n# Skin design\n\n---\nBody text.\n"
    path.write_text(content, encoding="utf-8")
    raw = {"display": {"skin": "synthetic-skin"},
           "terminal": {"stream_effect": {"enabled": "flash", "settle_frames": 9}}}
    with patch("hermes_cli.config.read_raw_config", return_value=raw), patch(
        "hermes_cli.skin_engine._resolve_skin_path", return_value=path
    ), caplog.at_level(logging.WARNING):
        cfg = _stream_effect_cfg()
    assert cfg["stream_effect"] == "decrypt"
    assert cfg["stream_effect_length"] == 23
    assert cfg["stream_effect_cascade_ticks"] == 4
    assert cfg["stream_effect_settle_frames"] == 9
    assert not caplog.records


def test_bundled_sisyphus_effect_loads_without_yaml_warning(caplog):
    """The reported Sisyphus startup failure must load the skin override."""
    path = Path(__file__).parents[2] / "hermes_cli/skins/sisyphus/DESIGN.md"
    with patch("hermes_cli.config.read_raw_config", return_value={
        "display": {"skin": "sisyphus"}
    }), patch("hermes_cli.skin_engine._resolve_skin_path", return_value=path), \
            caplog.at_level(logging.WARNING):
        cfg = _stream_effect_cfg()
    assert cfg["stream_effect"] == "generator"
    assert not caplog.records


# SEC's acceptance table is independent of the schema under test.
_SEC_PARAMETERS = {
    "length": (("gradient_tail",), "_length", 16, 0, 256),
    "settle_frames": (("glow_settle", "gradient_tail"), "_settle_frames", 12, 0, 120),
    "scramble_frames": (("decrypt", "nier"), "_scramble_frames", 24, 0, 120),
    "period": (("breathe",), "_period", 0.75, 1 / 60, 60.0),
    "morph_steps": (("glitch_morph",), "_morph_steps", 20, 0, 120),
    "cascade_ticks": (("cascade",), "_cascade_ticks", 2, 0, 120),
    "zalgo_marks": (("zalgo",), "_max_marks", 5, 0, 24),
    "fade_frames": (("cosmic",), "_fade_frames", 8, 0, 120),
    "gen_min_steps": (("generator",), "_min_steps", 3, 0, 120),
    "gen_max_steps": (("generator",), "_max_steps", 8, 0, 120),
    "gen_stagger": (("generator",), "_stagger", 1, 0, 120),
}
_SEC_COMMON = ("length", "settle_frames", "scramble_frames")


def _assert_sec_warnings(caplog, rejected):
    records = [record for record in caplog.records
               if record.name == "hermes_cli.stream_effects"]
    assert len(records) == bool(rejected)
    for field in rejected:
        assert field in records[0].getMessage()


def _assert_sec_construction(effect, name, expected):
    for key, (effects, attribute, default, _, _) in _SEC_PARAMETERS.items():
        if name in effects:
            value = getattr(effect, attribute)
            assert value == expected.get(key, default)
            assert type(value) is (float if key == "period" else int)


def _assert_sec_entry_points(name, values, expected, caplog, rejected=()):
    from hermes_cli.stream_effects import (
        _EFFECT_MAP, make_stream_effect, normalize_stream_effect_config,
    )

    output = {"stream_effect": name}
    for key, (effects, _, default, _, _) in _SEC_PARAMETERS.items():
        if key in expected or key in _SEC_COMMON or name in effects:
            output["stream_effect_" + key] = expected.get(key, default)

    for cfg in ({"enabled": name, **values},
                {"stream_effect": name,
                 **{"stream_effect_" + key: value for key, value in values.items()}}):
        caplog.clear()
        normalized = normalize_stream_effect_config(cfg)
        assert normalized == output
        _assert_sec_warnings(caplog, rejected)
        caplog.clear()
        assert normalize_stream_effect_config(normalized) == output
        assert not caplog.records
        for constructor in (make_stream_effect, _EFFECT_MAP[name]):
            caplog.clear()
            effect = constructor(cfg)
            assert type(effect) is _EFFECT_MAP[name]
            _assert_sec_construction(effect, name, expected)
            _assert_sec_warnings(caplog, rejected)

    caplog.clear()
    with patch("hermes_cli.config.read_raw_config", return_value={
        "terminal": {"stream_effect": {"enabled": name, **values}}
    }):
        read = _stream_effect_cfg()
    assert read == output
    _assert_sec_warnings(caplog, rejected)
    caplog.clear()
    _assert_sec_construction(make_stream_effect(read), name, expected)
    assert not caplog.records


@pytest.mark.parametrize("key", _SEC_PARAMETERS)
def test_sec_schema_forwards_every_supported_parameter(key, tmp_path, caplog):
    """Every effect must receive both endpoints and accepted numeric forms."""
    effects, _, default, minimum, maximum = _SEC_PARAMETERS[key]
    import yaml

    path = tmp_path / "synthetic.yaml"
    values = [(minimum, minimum), (maximum, maximum), (float(default), default),
              (f" \t+{default}\r\n", default), ("0" * 5000 + "1", 1)]
    if key != "period":
        values[3] = (f" \t+{default:03d}\r\n", default)
        values.append(("\v-0\f", 0))
    else:
        values.extend([(".5", 0.5), ("1.", 1.0), ("60.000", 60.0)])
    for name in effects:
        _assert_sec_entry_points(name, {}, {}, caplog)
        for value, resolved in values:
            supplied = {key: value}
            expected = {key: float(resolved) if key == "period" else resolved}
            if key == "gen_min_steps":
                supplied["gen_max_steps"] = 120
                expected["gen_max_steps"] = 120
            elif key == "gen_max_steps":
                supplied["gen_min_steps"] = 0
                expected["gen_min_steps"] = 0
            _assert_sec_entry_points(name, supplied, expected, caplog)
            path.write_text(yaml.safe_dump({"stream_effect": {
                "enabled": name, **supplied,
            }}), encoding="utf-8")
            caplog.clear()
            with patch("hermes_cli.config.read_raw_config", return_value={
                "terminal": {"stream_effect": "flash"},
                "display": {"skin": "synthetic"},
            }), patch("hermes_cli.skin_engine._resolve_skin_path", return_value=path):
                cfg = _stream_effect_cfg()
            assert cfg["stream_effect"] == name
            assert cfg["stream_effect_" + key] == expected[key]
            from hermes_cli.stream_effects import make_stream_effect
            _assert_sec_construction(make_stream_effect(cfg), name, expected)
            assert not caplog.records


@pytest.mark.parametrize("key", _SEC_PARAMETERS)
def test_sec_invalid_parameters_keep_effect_construction_safe(key, caplog):
    """Rejected values must use defaults without unsafe construction or extra warnings."""
    from hermes_cli.stream_effects import BreatheEffect

    effects, _, default, minimum, maximum = _SEC_PARAMETERS[key]
    invalid = [None, True, False, [], {}, object(), b"16", "", "1e1", "1_0",
               "1,0", "１２", "\u00a016\u00a0", "16\x00", "16\n0", "9" * 5000,
               float("nan"), float("inf"), -float("inf"),
               minimum - 1, maximum + 1, 10 ** 1000]
    if key != "period":
        invalid.extend([1.5, "16.0", ".5"])
    else:
        invalid.extend([0, "0", ".0", "-0.5"])
    for name in effects:
        for value in invalid:
            _assert_sec_entry_points(name, {key: value}, {key: default}, caplog, (key,))

    if key == "gen_min_steps":
        for supplied, expected in (
            ({"gen_min_steps": 9}, {"gen_min_steps": 3}),
            ({"gen_max_steps": 2}, {"gen_max_steps": 8}),
            ({"gen_min_steps": 9, "gen_max_steps": 2},
             {"gen_min_steps": 3, "gen_max_steps": 8}),
            ({"gen_min_steps": "bad", "gen_max_steps": 0},
             {"gen_min_steps": 3, "gen_max_steps": 8}),
        ):
            rejected = ("Generator pair",)
            if supplied.get("gen_min_steps") == "bad":
                rejected += ("gen_min_steps",)
            _assert_sec_entry_points("generator", supplied, expected, caplog, rejected)
        _assert_sec_entry_points(
            "generator", {"gen_min_steps": 0, "gen_max_steps": 0},
            {"gen_min_steps": 0, "gen_max_steps": 0}, caplog,
        )
        _assert_sec_entry_points(
            "generator", {"gen_min_steps": "bad", "gen_max_steps": 120},
            {"gen_min_steps": 3, "gen_max_steps": 120}, caplog,
            ("gen_min_steps",),
        )
        _assert_sec_entry_points(
            "generator", {"length": -1, "period": 0, "gen_min_steps": 9,
                          "gen_max_steps": 2},
            {"length": 16, "period": 0.75, "gen_min_steps": 3,
             "gen_max_steps": 8}, caplog,
            ("length", "period", "Generator pair"),
        )
    if key == "period":
        effect = BreatheEffect({"period": 0})
        assert effect._period == 0.75
        assert effect.render_tui("safe", "#FFD700", "#FFFFFF").plain == "safe"


def test_sec_skin_merge_preserves_declared_precedence(tmp_path, caplog):
    """Skins must override public fields while failures retain config and log tracebacks."""
    import yaml
    from hermes_cli.stream_effects import NoneEffect, make_stream_effect

    path = tmp_path / "synthetic.yaml"
    base = {"enabled": "gradient_tail", "length": 31, "settle_frames": 7,
            "stream_effect_length": 77, "stream_effect": "breathe"}
    cases = [
        ({"stream_effect": "nier"}, "nier", 31, False),
        ({"stream_effect": {"enabled": "cascade", "cascade_ticks": 4}},
         "cascade", 31, False),
        ({"stream_effect": {"length": 23}}, "gradient_tail", 23, False),
        ({"stream_effect": {"length": None}}, "gradient_tail", 16, True),
        ({"stream_effect": {"enabled": None}}, "none", 31, False),
        ({"stream_effect": {"stream_effect_length": 99, "stream_effect": "nier"}},
         "gradient_tail", 31, False),
        ({"stream_effect": "decrypt", "x-hermes": {
            "stream_effect": {"enabled": "cascade", "length": 19}}},
         "cascade", 19, False),
        ({"stream_effect": "decrypt", "x-hermes": {"stream_effect": None}},
         "gradient_tail", 31, False),
        ({"stream_effect": "decrypt", "x-hermes": {"stream_effect": {}}},
         "gradient_tail", 31, False),
        ({"stream_effect": "decrypt", "x-hermes": []}, "decrypt", 31, False),
    ]
    for value in (None, 4, [], True):
        cases.append(({"stream_effect": value}, "gradient_tail", 31, False))
    for value in ("missing-effect", [], True, 4, {}):
        cases.append(({"stream_effect": {"enabled": value}}, "none", 31, True))
    for skin, name, length, warning in cases:
        path.write_text(yaml.safe_dump(skin), encoding="utf-8")
        caplog.clear()
        with patch("hermes_cli.config.read_raw_config", return_value={
            "terminal": {"stream_effect": base}, "display": {"skin": "synthetic"}
        }), patch("hermes_cli.skin_engine._resolve_skin_path", return_value=path):
            cfg = _stream_effect_cfg()
        assert cfg["stream_effect"] == name
        assert cfg["stream_effect_length"] == length
        assert cfg["stream_effect_settle_frames"] == 7
        assert len(caplog.records) == warning
        skin_effect = skin.get("stream_effect")
        if isinstance(skin_effect, dict) and "cascade_ticks" in skin_effect:
            assert cfg["stream_effect_cascade_ticks"] == 4
        if name == "none":
            assert isinstance(make_stream_effect(cfg), NoneEffect)

    for value in ("breathe", {}, None, [], 4, True):
        caplog.clear()
        with patch("hermes_cli.config.read_raw_config", return_value={
            "terminal": {"stream_effect": value}
        }):
            cfg = _stream_effect_cfg()
        assert cfg["stream_effect"] == ("breathe" if value == "breathe" else "none")
        assert not caplog.records

    raw = {"terminal": {"stream_effect": base}, "display": {"skin": "synthetic"}}
    for target, error, message, expected_name in (
        ("hermes_cli.config.read_raw_config", OSError("config unavailable"),
         "failed to read config", "none"),
        ("hermes_cli.skin_engine._resolve_skin_path", OSError("resolution unavailable"),
         "failed to resolve skin", "gradient_tail"),
        ("hermes_cli.tui.widgets._stream_effect.open", OSError("skin unavailable"),
         "failed to load skin", "gradient_tail"),
    ):
        caplog.clear()
        with patch("hermes_cli.config.read_raw_config", return_value=raw), patch(
            "hermes_cli.skin_engine._resolve_skin_path", return_value=path
        ), patch(target, side_effect=error):
            cfg = _stream_effect_cfg()
        assert cfg["stream_effect"] == expected_name
        assert cfg["stream_effect_length"] == (16 if expected_name == "none" else 31)
        assert len(caplog.records) == 1
        assert message in caplog.records[0].getMessage()
        assert caplog.records[0].exc_info[1] is error


def test_sec_factory_and_direct_constructors_share_schema(caplog):
    """The config comment is a user-kept copy of _EFFECT_MAP; defaults must also match."""
    import ast
    import inspect
    import threading
    from hermes_cli import config, stream_effects as se

    assert set(se.STREAM_EFFECT_SCHEMA) == set(_SEC_PARAMETERS)
    for key, (effects, _, default, minimum, maximum) in _SEC_PARAMETERS.items():
        field = se.STREAM_EFFECT_SCHEMA[key]
        assert field.internal_key == "stream_effect_" + key
        assert field.effects == effects
        assert (field.default, field.minimum, field.maximum) == (default, minimum, maximum)
        assert config.DEFAULT_CONFIG["terminal"]["stream_effect"][key] == default
    constants = {node.value for node in ast.walk(ast.parse(inspect.getsource(se)))
                 if isinstance(node, ast.Constant) and isinstance(node.value, str)
                 and node.value.startswith("stream_effect_")}
    assert constants == {field.internal_key for field in se.STREAM_EFFECT_SCHEMA.values()}
    assert se.VALID_EFFECTS == list(se._EFFECT_MAP)
    lines = inspect.getsource(config).splitlines()
    start = next(i for i, line in enumerate(lines)
                 if line.lstrip().startswith("# Effect names (owner: _EFFECT_MAP"))
    comments = []
    for line in lines[start + 1:]:
        if line.lstrip().startswith('"enabled"'):
            break
        comments.append(line.strip().removeprefix("#").strip())
    assert [name.strip() for name in " ".join(comments).split("|")] == list(se._EFFECT_MAP)

    for name, cls in se._EFFECT_MAP.items():
        _assert_sec_entry_points(name, {}, {}, caplog)
        lock = threading.Lock()
        assert se.make_stream_effect({"enabled": name}, lock)._lock is lock
        assert cls({"enabled": "breathe"})._cfg["stream_effect"] == name

    supplied = {key: values[2] for key, values in _SEC_PARAMETERS.items()}
    _assert_sec_entry_points("none", supplied, supplied, caplog)

    class CustomNier(se.NierEffect):
        pass

    class CustomBase(se.StreamEffectRenderer):
        pass

    assert CustomNier({"stream_effect": "decrypt"})._cfg["stream_effect"] == "nier"
    assert CustomBase({"enabled": "breathe"})._cfg["stream_effect"] == "breathe"

    for cfg, effect, expected, warning in (
        ({}, None, "none", False),
        ({"enabled": None, "stream_effect": "breathe"}, None, "breathe", False),
        ({"enabled": "flash", "stream_effect": "breathe"}, None, "flash", False),
        ({"enabled": "flash"}, "nier", "nier", False),
        ({"enabled": [], "stream_effect": "breathe"}, None, "none", True),
        ({"enabled": {}}, None, "none", True),
        ({"enabled": False}, None, "none", True),
        ({"enabled": ""}, None, "none", True),
        ({"enabled": "missing-effect"}, None, "none", True),
        ({"enabled": 3}, None, "none", True),
        ({}, [], "none", True),
    ):
        caplog.clear()
        normalized = se.normalize_stream_effect_config(cfg, effect)
        assert normalized["stream_effect"] == expected
        _assert_sec_warnings(caplog, ("effect name",) if warning else ())
        caplog.clear()
        assert se.normalize_stream_effect_config(normalized) == normalized
        assert not caplog.records
        if effect is None:
            caplog.clear()
            assert type(se.make_stream_effect(cfg)) is se._EFFECT_MAP[expected]
            _assert_sec_warnings(caplog, ("effect name",) if warning else ())

    for value in (7, None):
        caplog.clear()
        cfg = {"enabled": "gradient_tail", "length": value,
               "stream_effect_length": 99, "cascade_ticks": 4,
               "color": "#123456", "speed": 8, "unknown": 2}
        normalized = se.normalize_stream_effect_config(cfg)
        assert normalized == {"stream_effect": "gradient_tail", "stream_effect_length":
                              16 if value is None else 7,
                              "stream_effect_settle_frames": 12,
                              "stream_effect_scramble_frames": 24,
                              "stream_effect_cascade_ticks": 4}
        _assert_sec_warnings(caplog, ("length",) if value is None else ())
        caplog.clear()
        effect = se.make_stream_effect(cfg)
        assert effect._length == (16 if value is None else 7)
        _assert_sec_warnings(caplog, ("length",) if value is None else ())

    caplog.clear()
    se.make_stream_effect({"enabled": [], "length": -1,
                           "gen_min_steps": 9, "gen_max_steps": 2})
    _assert_sec_warnings(caplog, ("effect name", "length", "Generator pair"))
    caplog.clear()
    assert se.make_stream_effect({"enabled": "gradient_tail", "length": 7,
                                  "stream_effect_length": None})._length == 7
    assert not caplog.records
