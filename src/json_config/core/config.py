import copy
import logging
import types
import typing
from collections.abc import Mapping

from pydantic import BaseModel
from pydantic_core import to_jsonable_python

from ..utils import layer_helpers
from .config_values import ConfigValues
from .layer_manager import ConfigLayerManager, get_layer_manager

LOGGER = logging.getLogger(__name__)
ValuesTypeVar = typing.TypeVar("ValuesTypeVar", bound="ConfigValues")


class LayeredConfig[ValuesTypeVar]:
    """Layered configuration class.

    Provides a way to access and update config values from multiple layers.

    Example:
        ```python
        class ExampleValues(ConfigValues):
            int_value: int = 0
            str_value: str = ""
            list_value: list[str] = Field(
                default_factory=list,
            )

        class ExampleConfig(LayeredConfig[ExampleValues]):
            VALUES_CLASS = ExampleValues
            NAME = "example"
    """

    VALUES_CLASS: type[ValuesTypeVar] = ValuesTypeVar
    NAME: str | None = None

    def __init__(
        self,
        layer_manager: ConfigLayerManager | None = None,
        layer_filter: str | None = None,
    ):
        """Initialize the config.

        Args:
            layer_manager (ConfigLayerManager | None, optional): The config manager
                to use, by default None (the manager named ``NAME`` is
                retrieved or created).
            layer_filter (str | None, optional): The layer filter to use,
                by default None (the root layer is used).

        Raises:
            NotImplementedError: If no layer manager is given and ``NAME``
                is not defined by the subclass.
        """
        if self.NAME is None:
            raise NotImplementedError(
                f"{self.__class__.__name__} must define the NAME class variable"
            )

        self._layer_manager = layer_manager or get_layer_manager(self.NAME)
        self._layer_filter: str | None = layer_filter
        self._values: ValuesTypeVar = self.VALUES_CLASS()

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(layer_filter={self._layer_filter})"

    @property
    def is_valid_filter(self) -> bool:
        """Return whether the layer filter is valid.

        Returns:
            bool: True if the layer filter is valid, False otherwise.
        """
        return self._layer_filter in self.layers

    @property
    def layer_manager(self) -> ConfigLayerManager:
        """
        Return the config layer manager.

        Raises:
            ValueError: If the config layer manager is not set.

        Returns:
            ConfigLayerManager: The config layer manager.
        """
        return self._layer_manager

    @property
    def root_layers(self) -> list[str]:
        """Return the root layers as a dict.

        Returns:
            dict[str, Any]: The root layers.
        """
        return self._layer_manager.root_layers

    @property
    def current_layer(self) -> str | None:
        """Return the layer this config reads up to and writes to.

        Returns:
            str: The current layer filter, or the first root layer if not set.

        Raises:
            ValueError: If the layer filter is not a registered layer.
        """
        if self._layer_filter is None:
            return self.root_layers[0]
        if not self.is_valid_filter:
            raise ValueError(
                f"Invalid layer filter: {self._layer_filter}, "
                f"valid options are: {self.layers}"
            )
        return self._layer_filter

    @property
    def layers(self) -> list[str]:
        """Return the list of layer names in topological order.

        Returns:
            list[str]: The list of layer names.
        """

        return list(self._layer_manager.sorted_names())

    @property
    def layer_filter(self) -> str | None:
        """Return the current layer filter.

        Returns:
            str | None: The current layer filter, or None if not set.
        """
        return self._layer_filter

    @layer_filter.setter
    def layer_filter(self, layer_name: str | None):
        self._layer_filter = layer_name

    @property
    def values(self) -> ValuesTypeVar:
        """Return the current values object.

        Returns:
            T: The current values object.
        """
        return self._values

    def resolve(self) -> dict[str, typing.Any]:
        """Resolve the current values from the config manager.

        Values are rebuilt from the defaults, so unsaved edits are discarded.

        Returns:
            dict[str, typing.Any]: The resolved values.
        """
        self.layer_manager.load_all()
        resolved_dict = self.layer_manager.resolve(up_to=self.current_layer)
        self._values = self.VALUES_CLASS().replace(resolved_dict)

        return resolved_dict

    def defaults(self) -> ConfigValues:
        """Return the default values for this config.

        Returns:
            ConfigValues: The default values.
        """

        return self.VALUES_CLASS()

    def write_to_layer(self, layer_name: str):
        """Write the current values to the specified layer.

        Only the fields whose current value differs from what would be
        resolved from *layer_name*'s own dependencies (i.e. without this
        layer's own contribution) are written. This keeps a layer's file
        limited to its own overrides rather than a full copy of inherited
        values, while still allowing the very first write to a brand new,
        previously-empty layer to persist correctly (previously, writes
        were filtered down to keys already present in the layer's data,
        which meant nothing could ever be written to a fresh layer).

        The diff is computed recursively, so nested category values are
        pruned on a per-field basis: if only part of a nested category still
        diverges from the baseline, only that part is kept as an override,
        and fields that now match the baseline (at any depth) are dropped.

        Args:
            layer_name: The name of the layer to write to.
        """

        layer = self.layer_manager[layer_name]
        baseline = self.layer_manager.resolve_many(*layer.depends_on)
        current_dict = to_jsonable_python(self._values.to_dict())
        diff = layer_helpers.deep_diff_dicts(current_dict, to_jsonable_python(baseline))
        if layer.depends_on:
            defaults = to_jsonable_python(self.VALUES_CLASS().to_dict())
            layer_helpers.drop_unchanged_defaults(self._values, diff, baseline, defaults)
        layer.replace_data(diff)

    def source_of(self, field_path: str) -> str | None:
        """Return the layer that provides a value.

        Only the current layer and the layers beneath it are considered. For a
        category or dict, this is the highest layer that sets any part of it.
        Unsaved edits to `values` are not reflected. Call `resolve` first so
        that the layers are loaded.

        Args:
            field_path: A field name or dot-separated path, using attribute
                names or aliases, e.g. ``"window.width"``.

        Returns:
            str | None: The layer name, or `None` if the value is a default.

        Raises:
            ValueError: If *field_path* or the layer filter is invalid.
        """
        path = self._resolve_path(field_path)[1]
        names = self.layer_manager.sorted_names(up_to=self.current_layer)
        for name in reversed(names):
            data = self.layer_manager[name].get_data()
            if layer_helpers.get_nested(data, path) is not (
                layer_helpers.UNSET_DICT_VALUE
            ):
                return name
        return None

    def is_overridden(self, field_path: str) -> bool:
        """Return whether the current layer itself sets a value.

        Unsaved edits to `values` are not reflected. On a root layer every
        value stored in the layer counts, including seeded defaults.

        Args:
            field_path: A field name or dot-separated path, using attribute
                names or aliases.

        Returns:
            bool: True if the current layer's data contains the value.

        Raises:
            ValueError: If *field_path* or the layer filter is invalid.
        """
        path = self._resolve_path(field_path)[1]
        data = self.layer_manager[self.current_layer].get_data()
        value = layer_helpers.get_nested(data, path)
        return value is not layer_helpers.UNSET_DICT_VALUE

    def revert_value(self, field_path: str) -> None:
        """Revert a value to what is inherited from the current layer's
        dependencies, discarding any override for it on that layer.

        This removes the override from the current layer's data and updates
        `values` with what `resolve` would give without it (falling back to
        the default if no dependency provides a value). Call `save` afterwards
        to persist the change.

        Args:
            field_path: A field name or dot-separated path, using attribute
                names or aliases. Reverting a category discards all of its
                overrides; a nested path, including a key of a dict field,
                leaves its siblings untouched, e.g.::

                    config.revert_value("window.width")

        Raises:
            ValueError: If *field_path* or the layer filter is invalid.
        """
        field_count, path = self._resolve_path(field_path)
        layer = self.layer_manager[self.current_layer]
        layer.unset_path(path)

        inherited = self._inherited_values(layer.depends_on)
        value = layer_helpers.get_nested(inherited, path)
        if len(path) > field_count:
            # A dict key: replace the whole field, changing only that key.
            path, keys = path[:field_count], path[field_count:]
            current = layer_helpers.get_nested(self._values.to_dict(), path)
            current = copy.deepcopy(to_jsonable_python(current))
            if not isinstance(current, dict):
                return
            if value is layer_helpers.UNSET_DICT_VALUE:
                layer_helpers.pop_nested(current, keys)
            else:
                current = layer_helpers.deep_merge_dicts(
                    current, layer_helpers.nest_value(keys, value)
                )
            value = current

        if value is not layer_helpers.UNSET_DICT_VALUE:
            self._values = self._values.replace(layer_helpers.nest_value(path, value))

    def revert_all(self) -> None:
        """Discard every override on the current layer.

        `values` is rebuilt from the layer's dependencies and the defaults, so
        unsaved edits are discarded too. Call `save` afterwards to persist.

        Raises:
            ValueError: If the layer filter is invalid.
        """
        layer = self.layer_manager[self.current_layer]
        layer.replace_data({})
        baseline = self.layer_manager.resolve_many(*layer.depends_on)
        self._values = self.VALUES_CLASS().replace(baseline)

    def _inherited_values(self, depends_on: list[str]) -> dict[str, typing.Any]:
        """Return the values provided by *depends_on* and the defaults."""
        baseline = self.layer_manager.resolve_many(*depends_on)
        return self.VALUES_CLASS().replace(baseline).to_dict()

    def _resolve_path(self, field_path: str) -> tuple[int, tuple[str, ...]]:
        """Translate *field_path* into the keys used in layer data.

        Args:
            field_path: A field name or dot-separated path, using attribute
                names or aliases.

        Returns:
            tuple: The number of leading keys that are fields, and all keys.
                Any keys after the fields address entries of a dict value.

        Raises:
            ValueError: If the path does not exist on ``VALUES_CLASS``.
        """
        parts = field_path.split(".")
        values_class: type[ConfigValues] | None = self.VALUES_CLASS
        keys: list[str] = []
        annotation: typing.Any = None
        for index, part in enumerate(parts):
            if values_class is None:
                if part and _is_mapping_like(annotation):
                    return index, (*keys, *parts[index:])
                break

            for name, field in values_class.model_fields.items():
                key = values_class._field_key(name, field)
                if part in (name, key):
                    keys.append(key)
                    annotation = field.annotation
                    values_class = _category_class(annotation)
                    break
            else:
                break
        else:
            return len(keys), tuple(keys)

        raise ValueError(
            f"'{field_path}' is not a field of {self.VALUES_CLASS.__name__}"
        )

    def reset(self):
        """Reset the current values to the defaults."""
        self._values = self.VALUES_CLASS()

    def save(self):
        """Save the current values to the active layer."""
        self.layer_manager.seed_root_layers(self.values.get_defaults())
        current_layer = self.current_layer
        self.write_to_layer(current_layer)
        self.layer_manager.save(current_layer)


def _union_members(annotation: typing.Any) -> tuple[typing.Any, ...]:
    """Return the member types of a union, or *annotation* itself."""
    if typing.get_origin(annotation) in (typing.Union, types.UnionType):
        return typing.get_args(annotation)
    return (annotation,)


def _category_class(annotation: typing.Any) -> type[ConfigValues] | None:
    """Return the `ConfigValues` subclass in *annotation*, if there is one."""
    for member in _union_members(annotation):
        if isinstance(member, type) and issubclass(member, ConfigValues):
            return member
    return None


def _is_mapping_like(annotation: typing.Any) -> bool:
    """Return whether values of *annotation* can be addressed by key."""
    for member in _union_members(annotation):
        origin = typing.get_origin(member) or member
        if member is typing.Any:
            return True
        if isinstance(origin, type) and issubclass(origin, (Mapping, BaseModel)):
            return True
    return False
