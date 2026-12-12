"""Strict CSV parsing and atomic output, without third-party dependencies."""

import csv
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path


def read_rows(path, required, *, delimiter=",", encoding="utf-8-sig"):
    """Yield (physical line number, row); reject ambiguous or ragged CSVs."""
    if len(delimiter) != 1 or delimiter in "\r\n\0":
        raise ValueError("delimiter must be one non-newline character")
    try:
        with open(path, encoding=encoding, newline="") as stream:
            reader = csv.DictReader(stream, delimiter=delimiter, strict=True)
            headers = reader.fieldnames or []
            if not headers or any(not h.strip() for h in headers):
                raise ValueError(f"{path}: missing or blank CSV headers")
            if len(headers) != len(set(headers)):
                raise ValueError(f"{path}: duplicate CSV headers")
            if not set(required).issubset(headers):
                raise ValueError(f"{path}: expected columns {sorted(required)}")
            for row in reader:
                if None in row or any(v is None for v in row.values()):
                    raise ValueError(f"{path}:{reader.line_num}: incorrect number of fields")
                yield reader.line_num, row
    except (csv.Error, UnicodeError, LookupError) as exc:
        raise ValueError(f"{path}: cannot parse CSV: {exc}") from exc


def same_path(left, right):
    """Recognize spelling aliases, symlinks, and existing hard links."""
    left, right = Path(left), Path(right)
    return left.resolve() == right.resolve() or (
        left.exists() and right.exists() and os.path.samefile(left, right)
    )


def protect_outputs(inputs, outputs):
    """Reject output/input aliasing and colliding outputs before writing."""
    checked = list(inputs)
    for output in outputs:
        if any(same_path(output, other) for other in checked):
            raise ValueError("Output must not overwrite an input file or another output")
        checked.append(output)


@contextmanager
def atomic_text(path):
    """Replace one output only after successful writing; clean up on failure."""
    path = Path(path)
    name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="", dir=path.parent, delete=False
        ) as stream:
            name = stream.name
            yield stream
        os.replace(name, path)
    finally:
        if name is not None and os.path.exists(name):
            os.unlink(name)
