"""Tests for config loading, merging and validation."""

from __future__ import annotations

import pytest

from boxmouse.config import DEFAULT_LAYERS, Config, load, validate


def write(tmp_path, body: str):
    path = tmp_path / "config.toml"
    path.write_text(body, encoding="utf-8")
    return path


class TestDefaults:
    def test_defaults_are_valid(self):
        validate(Config())

    def test_every_default_binding_names_a_real_input(self):
        from boxmouse.xinput import ALL_INPUT_NAMES

        for layer, bindings in DEFAULT_LAYERS.items():
            for name in bindings:
                assert name in ALL_INPUT_NAMES, f"{layer}.{name}"

    def test_every_layer_reference_resolves(self):
        cfg = Config()
        for layer, bindings in cfg.layers.items():
            for name, action in bindings.items():
                verb, _, arg = action.partition(":")
                if verb == "layer":
                    assert arg in cfg.layers, f"{layer}.{name} -> {arg}"

    def test_every_snippet_reference_resolves(self):
        cfg = Config()
        for layer, bindings in cfg.layers.items():
            for name, action in bindings.items():
                verb, _, arg = action.partition(":")
                if verb == "snippet":
                    assert arg in cfg.snippets, f"{layer}.{name} -> {arg}"

    def test_missing_file_falls_back_to_defaults(self, tmp_path):
        cfg = load(tmp_path / "nope.toml")
        assert cfg.source is None
        assert cfg.layers["base"]["a"] == "mouse.button:left"


class TestMerging:
    def test_overriding_one_binding_keeps_the_others(self, tmp_path):
        cfg = load(write(tmp_path, '[layers.base]\na = "key:space"\n'))
        assert cfg.layers["base"]["a"] == "key:space"
        assert cfg.layers["base"]["x"] == "mouse.button:right"

    def test_empty_string_removes_a_binding(self, tmp_path):
        cfg = load(write(tmp_path, '[layers.base]\nb = ""\n'))
        assert "b" not in cfg.layers["base"]

    def test_scalar_sections_override(self, tmp_path):
        cfg = load(write(tmp_path, "[cursor]\nspeed = 900.0\nexponent = 1.5\n"))
        assert cfg.cursor.speed == 900.0
        assert cfg.cursor.exponent == 1.5
        assert cfg.cursor.deadzone == 0.20  # untouched

    def test_custom_layer_and_snippet(self, tmp_path):
        cfg = load(
            write(
                tmp_path,
                '[snippets]\nhello = "hi there\\n"\n'
                '[layers.base]\ny = "snippet:hello"\n',
            )
        )
        assert cfg.layers["base"]["y"] == "snippet:hello"
        assert cfg.snippets["hello"] == "hi there\n"

    def test_source_records_the_file(self, tmp_path):
        path = write(tmp_path, "[cursor]\nspeed = 100.0\n")
        assert load(path).source == path


class TestValidation:
    def test_unknown_input_name_is_rejected(self, tmp_path):
        with pytest.raises(ValueError, match="unknown input"):
            load(write(tmp_path, '[layers.base]\nz_button = "key:a"\n'))

    def test_unknown_option_is_rejected(self, tmp_path):
        with pytest.raises(ValueError, match="unknown option"):
            load(write(tmp_path, "[cursor]\nsped = 900.0\n"))

    def test_dangling_layer_reference_is_rejected(self, tmp_path):
        with pytest.raises(ValueError, match="missing layer"):
            load(write(tmp_path, '[layers.base]\ny = "layer:nowhere"\n'))

    def test_unknown_snippet_is_rejected(self, tmp_path):
        with pytest.raises(ValueError, match="unknown snippet"):
            load(write(tmp_path, '[layers.base]\ny = "snippet:nope"\n'))

    def test_bad_deadzone_is_rejected(self, tmp_path):
        with pytest.raises(ValueError, match="deadzone"):
            load(write(tmp_path, "[cursor]\ndeadzone = 1.5\n"))

    @pytest.mark.parametrize("hz", [0, 19, 1001])
    def test_poll_rate_bounds(self, tmp_path, hz):
        with pytest.raises(ValueError, match="poll_hz"):
            load(write(tmp_path, f"[general]\npoll_hz = {hz}\n"))

    def test_bad_slot_is_rejected(self, tmp_path):
        with pytest.raises(ValueError, match="slot"):
            load(write(tmp_path, "[general]\nslot = 7\n"))
