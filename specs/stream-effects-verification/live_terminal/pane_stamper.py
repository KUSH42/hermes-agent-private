"""tmux pipe-pane sink for STE-T8: copy the pane byte stream and time-stamp each chunk.

Usage: pane_stamper.py BYTES INDEX
BYTES receives the raw stream. INDEX receives one "OFFSET MONOTONIC" line per chunk, where
OFFSET is the byte offset at which the chunk starts and MONOTONIC is time.monotonic() at its
read. The harness shares CLOCK_MONOTONIC with this process because both run on one host.
"""
import os
import sys
import time


def main() -> None:
    source = sys.stdin.buffer.raw
    offset = 0
    with open(sys.argv[1], "ab", buffering=0) as stream, open(sys.argv[2], "a", buffering=1) as index:
        while chunk := source.read(65536):
            index.write(f"{offset} {time.monotonic():.6f}\n")
            stream.write(chunk)
            offset += len(chunk)
        os.fsync(stream.fileno())


if __name__ == "__main__":
    main()
