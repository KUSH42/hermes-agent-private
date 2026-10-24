import pstats, sys
s = pstats.Stats(sys.argv[1]); s.sort_stats("cumulative")
for pat in sys.argv[2:]:
    s.print_callers(pat)
