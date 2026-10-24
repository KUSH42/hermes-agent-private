import gc
import inspect

from hermes_cli.tui.gc_policy import freeze_startup_heap, release_startup_heap


def test_regression_thq_d13_startup_heap_leaves_full_collections():
    """Each full collection scanned the startup heap again, about 28 ms per history frame gap."""
    startup_object = [object()]
    try:
        freeze_startup_heap()
        assert gc.get_freeze_count() > 0
        assert not any(item is startup_object for item in gc.get_objects(2))
    finally:
        release_startup_heap()
    assert gc.get_freeze_count() == 0


def test_regression_thq_d13_app_freezes_after_first_refresh_and_releases_on_unmount():
    """A freeze before mount misses the startup widgets; a missing release keeps them after exit."""
    from hermes_cli.tui.app import HermesApp
    assert "self.call_after_refresh(freeze_startup_heap)" in inspect.getsource(HermesApp.on_mount)
    assert "release_startup_heap()" in inspect.getsource(HermesApp.on_unmount)
