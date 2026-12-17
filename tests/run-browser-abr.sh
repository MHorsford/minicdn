#!/usr/bin/env bash
set -euo pipefail
umask 077
path_file=$1
evidence=$2
browser_work=$(mktemp -d -- "${ABR_BROWSER_TMP:-${TMPDIR:-/tmp}}/minicdn-abr-browser.XXXXXX")
cleanup() { rm -f -- "$browser_work/browser-abr.cjs"; rmdir -- "$browser_work"; }
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
cp tests/browser-abr.cjs "$browser_work/browser-abr.cjs"
script=$browser_work/browser-abr.cjs
if [[ "$ABR_NODE" == *.exe ]]; then
    # Node e Chrome do Windows usando o localhost publicado pelo Docker Desktop.
    script=$(wslpath -w "$script")
fi
python3 - "$path_file" <<'PY' | timeout -k 5s 55s "$ABR_NODE" "$script" | tee "$evidence/browser.json"
import json
import os
from pathlib import Path
import sys
print(json.dumps({
    "manager": "http://127.0.0.1:47083/",
    "master": "http://127.0.0.1:47089" + Path(sys.argv[1]).read_text(),
    "password": os.environ["CATALOG_TEST_PASSWORD"],
    "playwright": os.environ.get("ABR_PLAYWRIGHT"),
    "chrome": os.environ.get("ABR_CHROME"),
}))
PY
