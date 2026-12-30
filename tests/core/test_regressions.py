"""Regression tests for issue #46."""

import json
import pathlib

import pydantic
import pytest
from pydantic import Field, model_validator

from json_config.api import ConfigLayer, ConfigValues, LayeredConfig, get_layer_manager


class _WindowValues(ConfigValues):
    width: int = 800
    height: int = 600


class _Values(ConfigValues):
    size: int = 12
    theme: str = "light"
    items: list[str] = Field(default_factory=list)
    mapping: dict[str, int] = Field(default_factory=lambda: {"a": 1})
    note: str | None = None
    path: pathlib.Path = pathlib.Path("default")
    window: _WindowValues = Field(default_factory=_WindowValues, alias="window")


class _Config(LayeredConfig[_Values]):
    VALUES_CLASS = _Values
    NAME = "regressions"


def _make_config(tmp_path, root=None, user=None, layer_filter="user"):
    manager = get_layer_manager("regressions")
    for name, data, depends_on in (("root", root, []), ("user", user, ["root"])):
        file_path = tmp_path / f"{name}.json"
        if data is not None:
            file_path.write_text(json.dumps(data))
        manager.register(ConfigLayer(name, depends_on=depends_on, file_path=file_path))
    return _Config(layer_filter=layer_filter)


def _read(path: pathlib.Path):
    return json.loads(path.read_text())


def test_editing_inherited_list_is_saved_to_current_layer_only(tmp_path):
    config = _make_config(tmp_path)
    config.layer_manager["root"].set(items=["a"])

    baseline = config.layer_manager.resolve()
    config.values.items = baseline["items"]
    config.values.items.append("b")
    config.save()

    assert config.layer_manager["root"].get_data()["items"] == ["a"]
    assert _read(tmp_path / "user.json") == {"items": ["a", "b"]}


def test_layer_data_is_not_shared_with_callers():
    layer = ConfigLayer("layer")
    source = {"items": ["a"]}
    layer.replace_data(source)
    source["items"].append("b")
    layer.get_data()["items"].append("c")

    assert layer.get_data() == {"items": ["a"]}


@pytest.mark.parametrize("data", [{"size": "abc"}, {"window": 5}])
def test_resolve_rejects_invalid_values(tmp_path, data):
    config = _make_config(tmp_path, root=data)

    with pytest.raises(pydantic.ValidationError):
        config.resolve()


def test_replace_validates_all_fields_together():
    class RangeValues(ConfigValues):
        low: int = 0
        high: int = 10

        @model_validator(mode="after")
        def _ordered(self):
            if self.low > self.high:
                raise ValueError("low must not exceed high")
            return self

    values = RangeValues().replace({"low": 20, "high": 30})

    assert (values.low, values.high) == (20, 30)


@pytest.mark.parametrize("action", ["save", "revert"])
def test_unknown_layer_filter_does_not_touch_root(tmp_path, action):
    config = _make_config(tmp_path, root={"theme": "dark"}, layer_filter="usr")
    config.layer_manager.load_all()

    with pytest.raises(ValueError, match="Invalid layer filter"):
        config.save() if action == "save" else config.revert_value("theme")

    assert config.layer_manager["root"].get_data() == {"theme": "dark"}
    assert _read(tmp_path / "root.json") == {"theme": "dark"}


def test_resolve_after_switching_layer_drops_higher_values(tmp_path):
    config = _make_config(tmp_path, user={"theme": "dark"})
    config.resolve()
    config.layer_filter = "root"
    config.resolve()

    assert config.values.theme == "light"


def test_save_does_not_write_unchanged_defaults_to_child(tmp_path):
    config = _make_config(tmp_path, root={"window": {"width": 800}})
    config.resolve()
    config.save()

    assert not (tmp_path / "user.json").exists()


def test_save_keeps_whole_dict_field_missing_from_lower_layers(tmp_path):
    config = _make_config(tmp_path, root={})
    config.resolve()
    config.values.mapping = {"a": 1, "b": 2}
    config.save()
    config.resolve()

    assert config.values.mapping == {"a": 1, "b": 2}


def test_path_values_round_trip(tmp_path):
    config = _make_config(tmp_path)
    config.resolve()
    config.values.path = pathlib.Path("custom")
    config.save()
    config.resolve()

    assert config.values.path == pathlib.Path("custom")
    assert _read(tmp_path / "root.json")["path"] == "default"
    assert _read(tmp_path / "user.json") == {"path": "custom"}


def test_failed_save_leaves_file_intact(tmp_path):
    file_path = tmp_path / "layer.json"
    file_path.write_text('{"a": 1}')
    layer = ConfigLayer("layer", file_path=file_path)
    layer.set(a=2, b=object())

    with pytest.raises(ValueError):
        layer.save()

    assert _read(file_path) == {"a": 1}
    assert list(tmp_path.iterdir()) == [file_path]


def test_revert_restores_none_default(tmp_path):
    config = _make_config(tmp_path, user={"note": "x"})
    config.resolve()
    config.revert_value("note")

    assert config.values.note is None
