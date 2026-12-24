#!/bin/sh
# Exercise the installed CLI outside the source tree. Pass an archive or a PyPI requirement.
set -eu
requirement=${1:?Supply a wheel, source archive or package name}
work=$(mktemp -d)
python -m venv "$work/env"
. "$work/env/bin/activate"
unset PYTHONPATH
export MPLCONFIGDIR="$work/mpl"
python -m pip --isolated install --index-url https://pypi.org/simple --no-cache-dir "$requirement"
cd "$work"
python -m pip check
python - <<'PY'
import sys
from importlib.util import find_spec
from pathlib import Path

import siliconmind

assert siliconmind.__version__ == "1.0.0"
assert Path(siliconmind.__file__).is_relative_to(sys.prefix)
assert find_spec("torch") is None
PY
siliconmind --version
siliconmind generate input.json --macros 24 --mode hierarchical --seed 7
siliconmind place input.json random.json --algorithm random --seed 42
siliconmind place input.json multi.json --algorithm multi --seed 42
siliconmind check multi.json
siliconmind plot multi.json placement.png
test -s placement.png
