import os

import pytest

from duckfight.config import Rules, robot_directory
from duckfight.scene import build_arena


@pytest.fixture(scope="session")
def robot_dir():
    # Integration tests require the same separately obtained assets as the application.
    try:
        return robot_directory(os.environ.get("DUCKFIGHT_TEST_ROBOT_DIR"))
    except ValueError as error:
        pytest.skip(str(error))


@pytest.fixture(scope="session")
def arena(robot_dir):
    return build_arena(robot_dir, Rules())
