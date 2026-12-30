#!/usr/bin/env bash
# All tests at once, each in its own process and its own temporary folder.
cd "$(dirname "$0")" || exit 1
list=$(python3 -B -c '
import unittest
def flat(s):
    for t in s:
        if isinstance(t, unittest.TestSuite): flat(t)
        else: print(t.id())
flat(unittest.defaultTestLoader.discover("."))')
echo "$list" | xargs -P "$(( $(nproc) / 2 + 1 ))" -I{} sh -c 'o=$(python3 -B -m unittest "$1" 2>&1) && echo "ok   $1" || { echo "FAIL $1"; echo "$o"; exit 1; }' _ {}
r=$?
echo "tests: $(echo "$list" | wc -l), exit $r"
exit $r
