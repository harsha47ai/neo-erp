# Contributing

Thanks for your interest in Neo ERP. Bug reports, ideas and pull requests are all welcome.

## Ways to help

- **Open an issue** for bugs, unclear docs or feature ideas.
- **Send a pull request** for fixes, new tools, or a new module.
- **Share how you used it**, what worked and what didn't.

## Development setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -m pytest
```

The test suite runs fully offline with the mock model. No API key is needed.

## Pull requests

1. Fork the repo and create a branch from `main`.
2. Keep changes small and focused, one topic per pull request.
3. Add or update tests for behaviour you change, and make sure `python -m pytest` passes.
4. Put business rules in `neo_erp/services/` (or the module's own package), never in agent code. Agents call services through tools.
5. Any agent action that moves money, commits the company or changes master data must go through an approval and be recorded.
6. Use plain English and sentence-case headings in docs.
7. Keep examples generic: fictional companies and sample data only. Never include real customer or personal data, or secrets.

## Licence

By contributing, you agree that your contributions are licensed under the [Apache License 2.0](LICENSE).
