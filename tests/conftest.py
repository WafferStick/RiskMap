"""Shared test setup: every test gets its own copy of the data in a temporary folder."""

import json
import shutil
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

from app import create_app  # noqa: E402


@pytest.fixture
def data_dir(tmp_path):
    """A temporary copy of the real data files that a test may change freely."""
    shutil.copy(PROJECT / "data" / "zones.json", tmp_path / "zones.json")
    shutil.copy(PROJECT / "data" / "model_config.json", tmp_path / "model_config.json")
    shutil.copy(PROJECT / "data" / "earthquakes.json", tmp_path / "earthquakes.json")
    return tmp_path


@pytest.fixture
def app(data_dir):
    return create_app({
        "TESTING": True,
        "ZONES_PATH": str(data_dir / "zones.json"),
        "MODEL_PATH": str(data_dir / "model_config.json"),
        "EARTHQUAKES_PATH": str(data_dir / "earthquakes.json"),
    })


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def write_zones(data_dir):
    """Replace the country dataset with the given Python data."""
    def write(data):
        (data_dir / "zones.json").write_text(json.dumps(data), encoding="utf-8")
    return write


def make_zone(zone_id="TST", name="Test country", **indicators):
    values = {"coastal_flood": 50, "river_flood": 50, "tropical_cyclone": 50, "earthquake": 50, "tsunami": 50}
    values.update(indicators)
    return {"id": zone_id, "name": name, "location": {"lat": 25.0, "lng": 51.0}, "indicators": values}
