# Contributing

Open a focused issue describing the input, actual behavior and expected result.
Use only synthetic or thoroughly anonymized records: never upload customer
names, phones, addresses, credentials or private merchant exports.

Use Python 3.10 or later. Create a virtual environment and install development
tools with `python -m pip install -e . build ruff`. Before submitting:

```sh
python -m unittest discover -v
ruff check .
python -m build
```

Add regression tests for bugs and document new behavior. Keep financial rules
separate from CSV and CLI concerns. Avoid floats for money, ambiguous locale
guessing and silent record loss. Explain backward compatibility and any changed
financial definitions in your pull request. Maintain Python 3.10 compatibility.

AI-assisted contributions are welcome when the author reviews and understands
the result, verifies every claim and runs relevant checks. Disclose substantial
AI assistance in the PR. Contributors remain responsible for correctness,
licenses and privacy; generated activity or fabricated usage is unacceptable.

By contributing you agree that your changes are available under the MIT license.
