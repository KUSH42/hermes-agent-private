#!/usr/bin/env bash
[[ $(python3 primes.py) == "$(printf '%s\n' 2 3 5 7 11 13 17 19 23 29 31 37 41 43 47)" ]]
