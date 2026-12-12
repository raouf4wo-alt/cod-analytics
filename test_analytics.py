import contextlib
import io
import json
import tempfile
import unittest
from decimal import ROUND_DOWN, Inexact, Rounded, Subnormal, localcontext
from pathlib import Path

from cod_analytics import MetricsSchema, analyze_csv, calculate_metrics
from cod_analytics.cli import main


class AnalyticsTests(unittest.TestCase):
    def row(self, order_id="a", expected="100", received="0", status="delivered", **kwargs):
        return dict(
            order_id=order_id,
            expected_amount=expected,
            received_amount=received,
            status=status,
            **kwargs,
        )

    def test_empty_denominators(self):
        overall = calculate_metrics([])["overall"]
        self.assertEqual(overall["order_count"], 0)
        self.assertEqual(overall["booked_amount"], "0")
        self.assertIsNone(overall["delivery_rate"])
        self.assertIsNone(overall["settlement_rate"])

    def test_defined_rates_all_statuses(self):
        rows = [
            self.row(str(i), status=status)
            for i, status in enumerate(
                [
                    "delivered",
                    "delivered",
                    "returned",
                    "failed",
                    "cancelled",
                    "pending",
                    "in_transit",
                ]
            )
        ]
        result = calculate_metrics(rows)["overall"]
        self.assertEqual(result["delivery_rate"], "0.285714")
        self.assertEqual(result["return_rate"], "0.250000")
        self.assertEqual(result["attempt_success_rate"], "0.500000")
        self.assertEqual(result["cancellation_rate"], "0.142857")
        self.assertEqual(result["delivered_cod"], "200")

    def test_settlement_not_offset_by_overpayment(self):
        rows = [
            self.row("a", received="150"),
            self.row("b", received="0"),
            self.row("c", received="20", status="returned"),
        ]
        result = calculate_metrics(rows)["overall"]
        self.assertEqual(result["settlement_rate"], "0.500000")
        self.assertEqual(result["outstanding_cod"], "100")
        self.assertEqual(result["overpaid_cod"], "50")
        self.assertEqual(result["received_total"], "170")
        self.assertEqual(result["received_on_undelivered"], "20")

    def test_exact_arithmetic_with_low_caller_precision(self):
        with localcontext() as ctx:
            ctx.prec = 2
            result = calculate_metrics([self.row(expected="12345.67", received="12345.66")])
        self.assertEqual(result["overall"]["outstanding_cod"], "0.01")
        self.assertEqual(result["overall"]["booked_amount"], "12345.67")

    def test_caller_exponents_and_traps_do_not_change_rates_or_money(self):
        with localcontext() as caller:
            caller.prec, caller.Emin, caller.Emax = 2, -2, 2
            caller.rounding = ROUND_DOWN
            caller.traps[Inexact] = caller.traps[Rounded] = caller.traps[Subnormal] = True
            caller.flags[Inexact] = True
            before = (
                caller.prec,
                caller.Emin,
                caller.Emax,
                caller.rounding,
                dict(caller.traps),
                dict(caller.flags),
            )
            report = calculate_metrics(
                [
                    self.row("a", expected="12345.67", received="12345.66"),
                    self.row("b", expected="0", status="returned"),
                    self.row("c", expected="0.000001", received="0.000001", status="pending"),
                ]
            )["overall"]
            self.assertEqual(report["delivery_rate"], "0.333333")
            self.assertEqual(report["booked_amount"], "12345.670001")
            self.assertEqual(report["outstanding_cod"], "0.01")
            self.assertEqual(report["received_on_undelivered"], "0.000001")
            self.assertEqual(
                before,
                (
                    caller.prec,
                    caller.Emin,
                    caller.Emax,
                    caller.rounding,
                    dict(caller.traps),
                    dict(caller.flags),
                ),
            )

    def test_groups_and_global_counts(self):
        rows = [
            self.row("a", courier="b", region="south"),
            self.row("b", courier="a", region="north"),
            self.row("c", courier="b", region="south", status="returned"),
        ]
        report = calculate_metrics(iter(rows), group_by=["courier", "region"])
        self.assertEqual(report["groups"][0]["group"], {"courier": "a", "region": "north"})
        self.assertEqual(sum(g["metrics"]["order_count"] for g in report["groups"]), 3)
        self.assertEqual(report["overall"]["order_count"], 3)

    def test_duplicates_across_groups_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            calculate_metrics([self.row(courier="a"), self.row(courier="b")], group_by=["courier"])

    def test_currency_consistency(self):
        self.assertEqual(calculate_metrics([self.row(currency="DZD")])["currency"], "DZD")
        self.assertEqual(calculate_metrics([self.row()], currency="DZD")["currency"], "DZD")
        for rows, label in [
            ([self.row(currency="DZD"), self.row("b", currency="EUR")], None),
            ([self.row(currency="DZD")], "EUR"),
            ([self.row(currency="")], None),
            ([self.row(), self.row("b", currency="DZD")], None),
            ([self.row(currency="DZD"), self.row("b")], None),
        ]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                calculate_metrics(rows, currency=label)

    def test_invalid_records(self):
        for row in [
            self.row(order_id=""),
            self.row(status="unknown"),
            self.row(expected="NaN"),
            self.row(received="-1"),
            self.row(expected="1e2"),
            self.row(expected=1.5),
            self.row(expected="0.0000001"),
        ]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                calculate_metrics([row])

    def test_zero_amount_and_missing_received(self):
        report = calculate_metrics(
            [{"order_id": "001", "expected_amount": "0", "status": "delivered"}]
        )
        self.assertEqual(report["overall"]["delivery_rate"], "1.000000")
        self.assertIsNone(report["overall"]["settlement_rate"])
        self.assertEqual(report["overall"]["received_total"], "0")

    def test_configuration_and_group_validation(self):
        for options in [
            {"group_by": "courier"},
            {"group_by": ["x", "x"]},
            {"group_by": [""]},
            {"currency": "dzd"},
        ]:
            with self.subTest(options=options), self.assertRaises(ValueError):
                calculate_metrics([], **options)
        with self.assertRaises(ValueError):
            calculate_metrics([self.row()], group_by=["courier"])
        with self.assertRaises(ValueError):
            MetricsSchema(id_column="status")

    def test_csv_mapping_bom_and_cli_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, out = Path(tmp) / "in.csv", Path(tmp) / "out.json"
            path.write_text("\ufeffRef;Total;State\n001;2,50;delivered\n", encoding="utf-8")
            schema = MetricsSchema(
                id_column="Ref", amount_column="Total", status_column="State", decimal_separator=","
            )
            self.assertEqual(
                analyze_csv(path, schema=schema, delimiter=";")["overall"]["delivered_cod"], "2.50"
            )
            argv = [
                str(path),
                "--id-column",
                "Ref",
                "--amount-column",
                "Total",
                "--status-column",
                "State",
                "--decimal-separator",
                ",",
                "--delimiter",
                ";",
            ]
            self.assertEqual(main(argv + ["-o", str(out)]), 0)
            previous = out.read_text()
            self.assertEqual(json.loads(previous)["overall"]["order_count"], 1)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(argv + ["-o", str(path)]), 2)
                path.write_text("order_id,expected_amount,status\na,2,unknown\n")
                self.assertEqual(main([str(path), "-o", str(out)]), 2)
            self.assertEqual(out.read_text(), previous)


if __name__ == "__main__":
    unittest.main()
