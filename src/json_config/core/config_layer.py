import copy
import dataclasses
import json
import logging
import os
import pathlib
import shutil
from collections.abc import Sequence
from typing import Any

from pydantic_core import to_jsonable_python

from ..utils import layer_helpers

LOGGER = logging.getLogger(__name__)


@dataclasses.dataclass
class ConfigLayer:
    """A single named layer of configuration.

    Attributes:
        name:       Unique identifier for this layer.
        depends_on: Names of layers this layer overrides (must be registered
                    in the same manager before resolving).
        file_path:  Optional JSON file to persist / load this layer.
        _data:      Raw field-value mapping for this layer (partial is fine).
    """

    name: str
    depends_on: list[str] = dataclasses.field(default_factory=list)
    file_path: pathlib.Path | None = None
    _data: dict[str, Any] = dataclasses.field(default_factory=dict, repr=False)

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(name={self.name})"

    def set(self, **kwargs: Any) -> None:
        """Update this layer's values."""
        self._data.update(kwargs)

    def unset(self, *keys: str) -> None:
        """Remove *keys* from this layer's own data, if present.

        Used to drop overrides that have become redundant (i.e. equal to
        what would already be inherited from this layer's dependencies),
        keeping the layer limited to genuine overrides.

        Args:
            *keys: str
                The keys to remove from this layer's data.
        """
        for key in keys:
            self._data.pop(key, None)

    def unset_path(self, path: Sequence[str]) -> None:
        """Remove a (possibly nested) value from this layer's own data.

        Unlike `unset`, this can target a single leaf value nested
        within a category override (e.g. ``("category_a", "field_one")``)
        without discarding sibling overrides in that same category. Any
        parent container that becomes empty as a result is removed too.

        Args:
            path: Sequence of keys addressing the value to remove.
        """
        layer_helpers.pop_nested(self._data, path)

    def replace_data(self, data: dict[str, Any]) -> None:
        """Fully replace this layer's own data with *data*.

        Unlike `set`, this does not merge with the existing data -
        any previously-stored keys not present in *data* are dropped. Used
        when writing a fully pruned set of overrides back to the layer.

        Args:
            data: The new raw field-value mapping for this layer.
        """
        self._data = copy.deepcopy(data)

    def get_data(self) -> dict[str, Any]:
        """Return a deep copy of this layer's raw data."""
        return copy.deepcopy(self._data)

    def load(self) -> None:
        """Load values from *file_path* (if it exists).

        Raises:
            json.JSONDecodeError: If the file is not valid JSON.
            ValueError: If the file is not UTF-8 or not a JSON object.
        """
        if self.file_path is None:
            return

        if not self.file_path.is_file():
            LOGGER.warning(
                f"[{self.name}] No file found at {self.file_path}, skipping load."
            )
            return
        try:
            text = self.file_path.read_text(encoding="utf-8").strip()
        except UnicodeDecodeError as error:
            raise ValueError(
                f"[{self.name}] {self.file_path} is not valid UTF-8: {error}"
            ) from error
        if not text:
            LOGGER.warning(
                f"[{self.name}] Empty file at {self.file_path}, skipping load."
            )
            return
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as error:
            raise json.JSONDecodeError(
                f"[{self.name}] Invalid JSON in {self.file_path}: {error.msg}",
                error.doc,
                error.pos,
            ) from error

        if not isinstance(raw, dict):
            raise ValueError(f"[{self.name}] Expected a JSON object in {self.file_path}")
        self._data = raw
        LOGGER.info(f"[{self.name}] Loaded from {self.file_path}")

    def save(self) -> None:
        """Persist this layer's own values to *file_path*.

        The file is replaced atomically, so a failed save leaves the previous
        content in place.

        Raises:
            RuntimeError: If the layer has no *file_path*.
            ValueError: If a value cannot be represented in JSON.
        """
        if self.file_path is None:
            raise RuntimeError(f"Layer '{self.name}' has no file_path set.")

        # If layer has no data and the file does not exist, skip saving.
        if not self.get_data() and not self.file_path.is_file():
            LOGGER.debug(f"[{self.name}] No data to save, skipping.")
            return

        text = json.dumps(to_jsonable_python(self._data), indent=4)
        # Resolve so that a symlinked file is updated rather than replaced.
        target = self.file_path.resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        temp_path = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        try:
            temp_path.write_text(text, encoding="utf-8")
            if target.is_file():
                shutil.copymode(target, temp_path)
            os.replace(temp_path, target)
        finally:
            temp_path.unlink(missing_ok=True)
        LOGGER.info(f"[{self.name}] Saved to {self.file_path}")
