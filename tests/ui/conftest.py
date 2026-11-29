"""Shared set-up of the interface tests that build the real parts: a bare machine.

``bare_machine`` clears every model setting from the environment, puts the
data folder in the test's temporary folder, names the machine's zone
Europe/Budapest and works from the temporary folder, so that the wiring
module builds the same parts on every machine and writes nowhere else. The
tests that hand in parts of their own do not need it.
"""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def bare_machine(machine: Path) -> Path:
    """The data folder of a machine in Europe/Budapest with no model setting; not made yet."""
    return machine
