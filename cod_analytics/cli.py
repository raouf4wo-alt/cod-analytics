"""Compute defined COD snapshot metrics as exact JSON values."""

import argparse
import json
import sys
from pathlib import Path

from ._io import atomic_text, protect_outputs
from .core import MetricsSchema, analyze_csv


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("-o", "--output", type=Path)
    for flag, default in [
        ("id", "order_id"),
        ("amount", "expected_amount"),
        ("received", "received_amount"),
        ("status", "status"),
        ("currency", "currency"),
    ]:
        parser.add_argument(f"--{flag}-column", default=default)
    parser.add_argument("--group-by", action="append", default=[])
    parser.add_argument("--currency")
    parser.add_argument("--decimal-separator", choices=[".", ","], default=".")
    parser.add_argument("--delimiter", default=",")
    parser.add_argument("--encoding", default="utf-8-sig")
    args = parser.parse_args(argv)
    try:
        if args.output:
            protect_outputs([args.input], [args.output])
        options = {
            f"{key}_column": getattr(args, f"{key}_column")
            for key in ["id", "amount", "received", "status", "currency"]
        }
        schema = MetricsSchema(**options, decimal_separator=args.decimal_separator)
        report = analyze_csv(
            args.input,
            schema=schema,
            group_by=args.group_by,
            currency=args.currency,
            delimiter=args.delimiter,
            encoding=args.encoding,
        )
        output = json.dumps(report, indent=2) + "\n"
        if args.output:
            with atomic_text(args.output) as stream:
                stream.write(output)
        else:
            print(output, end="")
        return 0
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
