"""Enables coverage in child processes when COVERAGE_PROCESS_START is set."""
import os

if os.environ.get("COVERAGE_PROCESS_START"):
    try:
        import coverage

        coverage.process_startup()
    except Exception:
        pass
