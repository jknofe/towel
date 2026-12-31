# Development notes: towel

Run template and unit checks before committing:

```bash
python3 tests/check_templates.py
for t in tests/test_*.py; do python3 "$t" || exit 1; done
```

Keep template prose in plain imperative English with no em dashes. Keep
`const.REVIEWER_SHELL` and `ALLOWED` in `templates/hooks/reviewer_guard.py`
identical.
