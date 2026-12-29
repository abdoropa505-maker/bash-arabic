#!/usr/bin/env bash
# A handful of real failures, one after the other.
# Usage: bash examples/demo.sh          (Arabic, the default here)
#        DEMO_LANG=en bash examples/demo.sh

set -u

root="$(cd "$(dirname "$0")/.." && pwd)"
language="${DEMO_LANG:-ar}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

ba() {
    PYTHONPATH="$root" python3 -m bash_arabic --lang "$language" "$@"
}

section() {
    printf '\n\033[1m=== %s\033[0m\n' "$1"
}

section "1. a command that is not installed"
ba ffmpg -version

section "2. a path with a typo in it"
ba cat /etc/paswd

section "3. a Python package that is not installed"
ba python3 -c "import requests_that_is_missing"

section "4. a script without the execute bit"
printf '#!/usr/bin/env bash\necho hi\n' > "$work/job.sh"
chmod 644 "$work/job.sh"
ba "$work/job.sh"

section "5. a search that found nothing (not an error)"
ba grep -r "no-such-word-anywhere" "$root/README.md"

section "6. a folder where a file was expected"
ba cat "$work"

section "7. an error you already have, pasted in"
printf 'npm ERR! code E404\nnpm ERR! 404 Not Found - GET https://registry.npmjs.org/reactt\n' \
    | ba explain --code 1

printf '\nDone. Nothing above changed anything on the machine.\n'
