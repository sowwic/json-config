json-config
===========
v1.0.8
------
* Fix edits to lists inherited from lower layers not being saved (#46)
* Validate values loaded from layers, invalid values now raise `pydantic.ValidationError` (#46)
* Raise `ValueError` for an unknown `layer_filter` in `save()` and `revert_value()` instead of using the root layer (#46)
* Fix `resolve()` keeping values from a previously resolved higher layer (#46)
* Fix unchanged defaults being written to override layers, and seed only root layers that have no file (#46)
* Support saving `Path` and other non-JSON types, write layer files atomically (#46)
* Include `None` defaults in `ConfigValues.get_defaults()` (#46)
* Add `py.typed` marker and read `__version__` from package metadata, exported from `json_config` and `json_config.api` (#46)
* Add `LayeredConfig.source_of`, `is_overridden` and `revert_all` (#46)
* Fix `revert_value()` for categories and dict keys, accept attribute names or aliases and raise `ValueError` for unknown paths (#46)
* Add `names` argument to `register_from_paths_tree` (#46)
* Name the layer and file in errors for malformed layer files (#46)

v1.0.7
------
* Add pypi make targets, python pin file and docs (#10)

v1.0.6
------
* Add `make release` target
* Switch to using shared workflows from sowwic/gh-workflows
* Add method for querying value bounds by name
* Fix issue with 3.12 annotations, add 3.12 to test matrix (#35)

v1.0.5
------
* Add multi instance support for `ConfigLayerManager` (#27)

v1.0.4
------
* Add pre/post hooks for serialisation/deserialisation of `ConfigValues` (#24)

v1.0.3
------
* Migrate ConfigValues from dataclasses to pydantic (#21)

v1.0.2
------
* Implement clearance of non-overrides and value revert (#16)
* Prevent ConfigValues to be nested without specifying category metadata (#15)

v1.0.1
------
* Fixed: LayeredConfigManager.resolve(up_to=...) raised a bare KeyError instead of ValueError (#6)
* Fixed: LayeredConfig.write_to_layer could never write to a brand-new, previously-empty layer (#6)
* Deprecated SimpleConfig and related tests
* Added support for ConfigValues categories and nesting (#6)

v1.0.0
------
* Initial release
