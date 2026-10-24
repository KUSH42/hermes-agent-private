"""Profile the main thread of one benchmark node; diagnostic timing only."""
import cProfile
import os
import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    profile = cProfile.Profile()
    profile.enable()
    try:
        yield
    finally:
        profile.disable()
        profile.dump_stats(os.environ["THQ_CPU_RESULTS"])
