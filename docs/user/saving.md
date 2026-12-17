# Saving and reverting

## Saving only real overrides

`save()` compares the current values with what the layer's dependencies already
provide and writes only the differences. If you set a value back to what is
inherited, it disappears from the file.

```python
config = AppConfig(layer_filter="user")
config.resolve()

config.values.font_size = 16
config.save()   # user.json -> {"theme": "dark", "font_size": 16}

config.values.font_size = 14   # same as the project layer
config.save()   # user.json -> {"theme": "dark"}
```

The comparison goes down into nested categories, so a category keeps just the fields
that differ:

```python
config.values.window.width = 1024
config.save()   # user.json -> {"window": {"width": 1024}}
```

`write_to_layer(name)` does the diff and stores it on a layer **without** writing the
file, if you want to save later with `config.layer_manager.save(name)`.

## First save

`save()` first creates the file of every root layer that doesn't have one, seeded with
the defaults from your `ConfigValues` class. Existing files are not seeded. So the
first `save()` leaves you with a complete `defaults.json` that you can ship or edit,
and the layers above it hold only their overrides: a default that no lower layer
sets is not written to them. A layer that has no data and no
file is not written.

!!! warning
    Seeding covers **all** root layers, not just the one you save to. Registering a
    root layer with a `file_path` and calling `save()` creates that file.

Files are replaced atomically, so a failed save keeps the previous content. Values
such as `Path`, `datetime`, enums and sets are converted to their JSON form.

## Reverting a value

`revert_value()` removes a field's override from the current layer and restores the
inherited value (or the default). Nested values can be addressed with a dotted path.
Call `save()` afterwards to persist the change.

```python
config.revert_value("theme")
config.revert_value("window.width")   # only this leaf, siblings are kept
config.save()
```

Paths use attribute names or aliases. Reverting a category discards every override
inside it, while a nested path (including a key of a `dict` field) keeps its siblings.
An unknown path raises `ValueError`.

`revert_all()` discards every override on the current layer. Unsaved edits go too.

## Inspecting layers

```python
config.source_of("theme")           # "user", or None if it is the default
config.is_overridden("window")      # True if the current layer sets any of it
```

`source_of()` looks at the current layer and the layers beneath it. `is_overridden()`
looks only at the current layer. Both read the layers' data, so call `resolve()`
first; unsaved edits to `config.values` are not reflected. A key that a
`pre_deserialize` hook renames is not tracked to its old name.

## Resetting

`config.reset()` replaces the values with the defaults from `ConfigValues`, ignoring
every layer. `config.defaults()` returns a fresh default instance without touching
`config.values`. `resolve()` brings the layered values back.

`resolve()` rebuilds `config.values` from the defaults and the layers, so it discards
unsaved edits.
