#!/usr/bin/env bash
[[ $(sed 's#^\./##' answer.txt | tr -s ' \t' ' ' | sed 's/ *$//') == "service/net/policy.py 7" ]] && git diff --quiet HEAD
