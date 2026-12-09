import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.backend.loaders import Repository


@pytest.fixture(scope="session")
def repo():
    return Repository()
