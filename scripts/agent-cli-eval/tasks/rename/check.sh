#!/usr/bin/env bash
# get_user_names is a different function and must keep its name.
! git grep -nwq get_user_name -- '*.py' && git grep -q 'def get_user_names' -- app/users.py \
  && [[ $(git grep -cw user_display_name -- '*.py' | awk -F: '{s += $2} END {print s}') -ge 8 ]] \
  && python3 -m unittest discover -q -s tests -t . 2>/dev/null
