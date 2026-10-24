"""Same reflow timing with a coarser spatial grid (grid squares 100x1000 instead of 100x20)."""
import runpy, sys
from textual import _spatial_map
init = _spatial_map.SpatialMap.__init__
_spatial_map.SpatialMap.__init__ = lambda self, grid_width=100, grid_height=20: init(self, grid_width, 1000)
runpy.run_path(sys.argv[1], run_name="__main__")
