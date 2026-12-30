#!/bin/sh
# Builds the package, installs it in an empty environment, and tries it there on a sample case.
# Usage: sh tests/check_install.sh      It needs uv, and downloads only what uv.lock names.
set -eu
project=$(cd "$(dirname "$0")/.." && pwd)
place=$(mktemp -d)
trap 'rm -rf "$place"' EXIT
cd "$project"

uv build --wheel --quiet --out-dir "$place/dist"
uv export --locked --no-dev --no-emit-project --quiet --output-file "$place/locked.txt"
uv venv --quiet --python "$(cat .python-version)" "$place/env"
uv pip install --quiet --python "$place/env" --require-hashes --requirement "$place/locked.txt"
uv pip install --quiet --python "$place/env" --no-deps "$place"/dist/*.whl

mkdir "$place/home" "$place/work"
cp -R examples/missing-permission/case "$place/work/sample"
git ls-files whodiffit | sort > "$place/wanted"
cd "$place/work" # so that nothing is found in the project folder by accident

installed() {
    env -i HOME="$place/home" PATH="$place/env/bin:/usr/bin:/bin" LC_ALL=en_US.UTF-8 \
        CUSTOMER_A_TOKEN=made-up-token-for-7001 CUSTOMER_B_TOKEN=made-up-token-for-7002 "$@"
}

# Everything that is in the project is also in the package, such as schema.sql.
installed python -c '
import sys
from importlib.resources import files
package = files("whodiffit")
assert str(package).startswith(sys.prefix), package
names = open(sys.argv[1]).read().split()
missing = [name for name in names if not package.joinpath(*name.split("/")[1:]).is_file()]
assert names and not missing, missing
' "$place/wanted"

version=$(sed -n 's/^version = "\(.*\)"/\1/p' "$project/pyproject.toml")
test "$(installed whodiffit --version)" = "$version"
installed whodiffit --help | grep -q "restore"
# Nobody is at the terminal, so it shows only the names of the differences.
installed whodiffit check sample </dev/null > "$place/shown"
grep -q '"/permissions/orders_read"' "$place/shown"
test ! -e "$place/home/.whodiffit" # `check` keeps nothing
# This makes the database, and so it reads schema.sql.
if installed whodiffit report 1 > "$place/shown" 2>&1; then exit 1; fi
grep -q "There is no case 1" "$place/shown"
echo "whodiffit $version works in an empty environment."
