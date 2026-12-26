from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize(
    "script",
    [
        pytest.param("dev_identity.py", id="local identity"),
        pytest.param("seed_users.py", id="user seeding"),
    ],
)
def test_script_starts_without_the_import_path_pytest_adds(script: str) -> None:
    path = Path(__file__).parent.parent / "scripts" / script

    completed = subprocess.run([sys.executable, path, "--help"], capture_output=True)

    assert completed.returncode == 0
