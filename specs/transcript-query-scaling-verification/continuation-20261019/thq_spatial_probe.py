from textual._spatial_map import SpatialMap

original = SpatialMap.insert

def insert(self, regions_and_values):
    values = list(regions_and_values)
    width, height = self._grid_size
    self._grid_size = width, max(height, max((region.height for region, *_ in values), default=height))
    return original(self, values)

def pytest_configure(config):
    SpatialMap.insert = insert
    from textual._styles_cache import StylesCache
    from hermes_cli.tui.transcript.window import RangeSpacer
    original_init = RangeSpacer.__init__
    class SpacerCache(StylesCache):
        def set_dirty(self, *regions):
            return None
    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        self._styles_cache = SpacerCache()
    RangeSpacer.__init__ = init
