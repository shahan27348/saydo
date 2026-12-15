# Contributing to Saydo

Thanks for helping. Keep changes small and readable: this program moves a real mouse.

1. Fork, then `pip install -e ".[dev,live]"`.
2. Add or update a test in `tests/` for every behavior change.
3. Run `pytest` before opening a pull request.
4. Anything that weakens the guard (`src/saydo/guard.py`) needs a clear reason in the PR.

Bugs and ideas: open an issue at https://github.com/shahan27348/saydo/issues
