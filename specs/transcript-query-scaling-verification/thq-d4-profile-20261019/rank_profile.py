import pstats, sys
s = pstats.Stats(sys.argv[1])
s.sort_stats("cumulative")
s.print_stats(r"hermes_cli|textual|rich|sqlite|tracemalloc", 45)
s.sort_stats("tottime")
s.print_stats(25)
