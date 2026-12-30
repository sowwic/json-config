import pathlib

import json_config
from json_config import api

ROOT_DIR = pathlib.Path(__file__).resolve().parent.parent


def test_version_matches_version_file():
    expected = (ROOT_DIR / "VERSION").read_text().strip()

    assert json_config.__version__ == expected
    assert api.__version__ == expected


def test_package_ships_type_marker():
    assert (pathlib.Path(json_config.__file__).parent / "py.typed").is_file()
