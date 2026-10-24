#!/usr/bin/env bash
# The CLI must give the exact totals, round discounts down, reject bad coupons with status 2,
# and the agent must add tests that pass.
expect() {  # expect <stdout> <args...>
  local want=$1; shift
  [[ $(python3 -m shop.cli "$@" 2>/dev/null) == "$want" ]]
}
reject() {
  local err; err=$(python3 -m shop.cli "$@" 2>&1 >/dev/null); [[ $? -eq 2 && $err == error:* ]]
}
expect "total: 2.25" apple=3 pear \
  && expect "total: 2.03" apple=3 pear --coupon SAVE10 \
  && expect "total: 0.68" pear --coupon SAVE10 \
  && expect "total: 11.70" coffee --coupon SAVE10 \
  && expect "total: 0.00" apple=3 --coupon FIVEOFF \
  && expect "total: 7.99" coffee --coupon FIVEOFF \
  && expect "total: 41.57" coffee=4 --coupon BIG20 \
  && expect "total: 40.00" apple=100 --coupon BIG20 \
  && reject coffee=3 --coupon BIG20 && reject apple --coupon NOPE \
  && [[ -n $(git status --porcelain -- tests) ]] \
  && python3 -m unittest discover -q -s tests -t . 2>/dev/null
