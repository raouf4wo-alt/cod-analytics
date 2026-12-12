# COD Analytics

Calculate delivery, return, cancellation and settlement metrics from a snapshot
with one record per order. Use exact decimal arithmetic for money and explicitly
defined denominators for rates. Group by courier, region or other export fields
without silently dropping invalid records.

## Install and run

From this repository checkout (Python 3.10+):

```sh
python -m pip install .
cod-analytics examples/orders.csv -o metrics.json --group-by courier
python -m cod_analytics examples/orders.csv
```

Required columns: `order_id,expected_amount,status`. Optional columns:
`received_amount,currency` and any grouping fields. Allowed statuses:
`pending,in_transit,delivered,returned,cancelled,failed`. IDs are non-empty,
case-sensitive strings and must be unique after trimming, across all groups.
Unknown statuses, invalid amounts, duplicate IDs or mixed currencies fail the
entire run. This is a snapshot calculator, not an event-log deduplicator.

## Financial and rate definitions

All rates are fractions between 0 and 1, serialized as six-place decimal strings
with round-half-even rounding. A zero denominator produces JSON `null`.

Arithmetic uses a private Decimal context, including exponent limits and traps.
The caller's Decimal settings and signal flags are preserved; restrictive
caller contexts do not change amounts or the documented rounding of rates.

| Metric | Definition |
| --- | --- |
| delivery_rate | delivered / all orders, including pending and cancelled |
| return_rate | returned / (delivered + returned + failed) |
| attempt_success_rate | delivered / (delivered + returned + failed) |
| cancellation_rate | cancelled / all orders |
| settlement_rate | min(received, expected) summed per delivered order / delivered expected COD |
| booked_amount | expected amount across all orders |
| delivered_cod | expected amount of delivered orders |
| received_total | received amount across all orders |
| delivered_received | received amount on delivered orders |
| outstanding_cod | sum(max(expected - received, 0)) on delivered orders |
| overpaid_cod | sum(max(received - expected, 0)) on delivered orders |
| received_on_undelivered | received amount on all non-delivered orders |

Missing or blank `received_amount` is interpreted as zero, not proof the courier
has not paid: supply your settlement ledger for meaningful settlement metrics.
Settlement coverage is capped **per order**, so an overpayment cannot hide an
unpaid order. Monetary values are JSON strings; no binary floats are used.
Negative amounts, grouping separators and exponent notation are rejected.
Amounts support 28 integer and six fractional digits. Currency conversion, fee
inference, refunds, time-to-delivery and causal attribution are outside scope.
Snapshot rates depend on the age/cohort of the export; they are not forecasts.

If the `currency` column is present, every row must contain the same three-letter
uppercase code. `--currency DZD` labels exports with no currency column, or
checks that a present currency matches. Without either, currency is `null` and
the caller is responsible for supplying one currency. Empty snapshots return
zero counts/totals and null rates.

## Mapping and grouping

```sh
cod-analytics orders.csv --id-column Ref --amount-column Total --received-column Paid --status-column State --currency DZD --group-by courier --group-by region --delimiter ";" --decimal-separator "," -o report.json
```

`--currency-column`, `--encoding` and the flags above map exact header names.
Grouped output contains an `overall` object and a deterministically sorted
`groups` list of `{group: {...}, metrics: {...}}`. Grouping fields must exist and
be non-empty on each row. A row is counted once in overall and in exactly one
group. With no grouping the list is empty. Customer values are excluded from
reports unless you explicitly choose identifying group columns.

## Python API

```python
from cod_analytics import MetricsSchema, calculate_metrics, analyze_csv

report = calculate_metrics(
    [
        {
            "order_id": "SYN-1",
            "expected_amount": "100",
            "received_amount": "80",
            "status": "delivered",
            "courier": "synthetic-a",
        },
        {
            "order_id": "SYN-2",
            "expected_amount": "50",
            "status": "returned",
            "courier": "synthetic-a",
        },
    ],
    group_by=("courier",),
    currency="DZD",
)
assert report["overall"]["outstanding_cod"] == "20"
assert report["overall"]["delivery_rate"] == "0.500000"
# analyze_csv("orders.csv", schema=MetricsSchema(amount_column="Total"))
```

Exit codes: **0** successful computation, **2** invalid input/configuration,
arguments or I/O error. Errors identify the input record/field, never its raw
value. Duplicate/blank headers, ragged CSV and bad quoting fail explicitly.
Reports replace existing output atomically and cannot overwrite their input.
Memory grows with unique IDs and group combinations; input rows are streamed.

## Development

Python 3.10 or newer. No runtime dependencies; all data stays local.

```sh
python -m pip install -e . build ruff
python -m unittest discover -v
ruff check .
ruff format --check .
python -m build
```

CI tests Python 3.10, 3.12 and 3.15 on Windows/Linux, runs lint and format
checks, builds wheel and source distributions and checks the installed wheel
outside the checkout. See [CONTRIBUTING.md](CONTRIBUTING.md),
[ROADMAP.md](ROADMAP.md) and [LICENSE](LICENSE). All examples are synthetic.
This early release has no claimed adoption or registry publication.
