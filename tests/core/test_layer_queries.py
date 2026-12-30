"""Tests for layer queries, reverting and load errors (issue #46)."""

import json
import pathlib

import pytest
from pydantic import Field

from json_config.api import ConfigLayer, ConfigValues, LayeredConfig, get_layer_manager


class _WindowValues(ConfigValues):
    width: int = 800
    height: int = 600


class _Values(ConfigValues):
    theme: str = "light"
    size: int = Field(default=12, alias="fontSize")
    mapping: dict[str, int] = Field(default_factory=lambda: {"a": 1})
    window: _WindowValues = Field(default_factory=_WindowValues, alias="win")


class _Config(LayeredConfig[_Values]):
    VALUES_CLASS = _Values
    NAME = "queries"


def _make_config(root=None, user=None, layer_filter="user"):
    manager = get_layer_manager("queries")
    manager.register(ConfigLayer("root", _data=root or {}))
    manager.register(ConfigLayer("user", depends_on=["root"], _data=user or {}))
    config = _Config(layer_filter=layer_filter)
    config.resolve()
    return config


def test_source_of():
    config = _make_config(
        root={"theme": "dark", "win": {"width": 1}}, user={"fontSize": 9}
    )

    assert config.source_of("theme") == "root"
    assert config.source_of("size") == "user"
    assert config.source_of("window.width") == "root"
    assert config.source_of("win.height") is None

    config.layer_filter = "root"
    assert config.source_of("size") is None


def test_is_overridden_checks_only_current_layer():
    config = _make_config(root={"theme": "dark"}, user={"win": {"height": 5}})

    assert config.is_overridden("window")
    assert config.is_overridden("window.height")
    assert not config.is_overridden("window.width")
    assert not config.is_overridden("theme")


def test_revert_all():
    config = _make_config(root={"theme": "dark"}, user={"theme": "x", "fontSize": 9})

    config.revert_all()

    assert config.layer_manager["user"].get_data() == {}
    assert (config.values.theme, config.values.size) == ("dark", 12)
    assert config.layer_manager["root"].get_data() == {"theme": "dark"}


@pytest.mark.parametrize("method", ["revert_value", "is_overridden", "source_of"])
@pytest.mark.parametrize("path", ["nope", "window.nope", "theme.nope", "window."])
def test_unknown_path_is_rejected(method, path):
    config = _make_config()

    with pytest.raises(ValueError, match="not a field"):
        getattr(config, method)(path)


@pytest.mark.parametrize("path", ["window.height", "win.height"])
def test_revert_value_accepts_attribute_names_and_aliases(path):
    config = _make_config(user={"win": {"height": 5}})

    config.revert_value(path)

    assert config.values.window.height == 600
    assert config.layer_manager["user"].get_data() == {}


def test_revert_category_restores_fields_missing_from_lower_layers():
    config = _make_config(root={"win": {"width": 1}}, user={"win": {"height": 5}})

    config.revert_value("window")

    assert (config.values.window.width, config.values.window.height) == (1, 600)


@pytest.mark.parametrize(
    ("path", "expected"),
    [("mapping.a", {"a": 1, "b": 3}), ("mapping.b", {"a": 2})],
)
def test_revert_dict_key_keeps_siblings(path, expected):
    config = _make_config(user={"mapping": {"a": 2, "b": 3}})
    config.layer_manager["root"].set(mapping={"a": 1})

    config.revert_value(path)

    assert config.values.mapping == expected


def test_register_from_paths_tree_with_explicit_names():
    manager = get_layer_manager("queries")

    manager.register_from_paths_tree(
        {"a/user.json": {"b/user.json": {}}},
        names={"b/user.json": "project_user"},
    )

    assert manager.sorted_names() == ["user", "project_user"]
    assert manager["project_user"].depends_on == ["user"]
    assert manager["project_user"].file_path == pathlib.Path("b/user.json")


@pytest.mark.parametrize(
    ("content", "error"),
    [(b"{oops", json.JSONDecodeError), (b'{"a": "\xff"}', ValueError)],
)
def test_load_error_names_layer_and_file(tmp_path, content, error):
    file_path = tmp_path / "broken.json"
    file_path.write_bytes(content)

    with pytest.raises(error, match=r"\[user\].*broken\.json"):
        ConfigLayer("user", file_path=file_path).load()
