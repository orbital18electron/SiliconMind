# Working on SiliconMind

Use Python 3.11 and keep the baseline runnable on Apple Silicon with CPU only.
Keep rendering separate from scoring. Preserve multi-pin nets and explicit seeds.
Test geometric edge cases and hand-computed objective values. Record the inputs,
hardware and timing method for reported experiments. Treat GASA as a hypothesis
until comparisons support stronger claims.

Run `ruff check .`, `ruff format --check .` and `python -m pytest -q` before committing.
Keep local experiments under runs/ and out of version control.
