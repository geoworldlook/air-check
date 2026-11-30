"""pytest entry point for the Air Check self-tests.

The checks live in `aircheck/selftest.py` so that `python -m aircheck selftest` works without pytest
(for example inside the Docker image). This file runs the same checks as three pytest tests:
unit tests, repository checks (registry and protocol checksums) and an offline end-to-end run
on synthetic data (no network).
"""

from pathlib import Path

from aircheck import selftest


def test_units() -> None:
    selftest.unit_tests()


def test_repository() -> None:
    selftest.repo_checks()


def test_pipeline_end_to_end(tmp_path: Path) -> None:
    selftest.pipeline_test(tmp_path)
