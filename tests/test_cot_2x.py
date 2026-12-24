"""COT-2X (orden de Sander 24-dic-2026: «SI, ARREGLALO Y PON AL DIA EL COT»).

La CFTC publica dos informes por semana desde el 16-dic-2026. Las ventanas se miden en tiempo de calendario, como
en el script POS-G8, y el calendario de frescura conoce miércoles, viernes y las excepciones oficiales. Sin red.
"""
import csv
import datetime as dt
import math
import statistics as st
import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import pos_g8_cot_collector as C  # noqa: E402
from g8common import freshness as FR  # noqa: E402
from g8common import schedule as SC  # noqa: E402

START = date(2023, 1, 3)


def rows(days, value):
    out = []
    for i, d in enumerate(days):
        v = value(d)
        out.append({"report_date_as_yyyy_mm_dd": d.isoformat() + "T00:00:00.000", "open_interest_all": "100000",
                    "lev_money_positions_long": str(max(v, 0)), "lev_money_positions_short": str(max(-v, 0)),
                    "asset_mgr_positions_long": "10", "asset_mgr_positions_short": str(i % 7),
                    "m_money_positions_long_all": str(max(v, 0)), "m_money_positions_short_all": str(max(-v, 0))})
    return out


def wave(d):
    n = (d - START).days
    return int(20000 * math.sin(n / 90.0) + 30 * n)


WEEKLY = [START + dt.timedelta(weeks=i) for i in range(175)]
LAST = WEEKLY[-1]


class CalendarWindow(unittest.TestCase):
    def test_a_second_report_a_week_does_not_shorten_the_window(self):
        # Mismo posicionamiento, visto una o dos veces por semana durante el último año.
        extra = [d + dt.timedelta(days=2) for d in WEEKLY[-53:-1]]
        one = C.build_ccy("GBP", rows(WEEKLY, wave))
        two = C.build_ccy("GBP", rows(sorted(WEEKLY + extra), wave))
        self.assertAlmostEqual(one["lf_z"], two["lf_z"], delta=0.03)
        self.assertEqual(one["state"], two["state"])
        self.assertAlmostEqual(one["d_4w"], two["d_4w"], delta=1)
        self.assertAlmostEqual(one["d_13w"], two["d_13w"], delta=1)

    def test_z_is_the_one_of_780_weekday_bars(self):
        days = [d for d in WEEKLY]
        bars, d = [], LAST
        while len(bars) < 780:
            if d.weekday() < 5:
                bars.append(wave(max(x for x in days if x <= d)))
            d -= dt.timedelta(days=1)
        want = (bars[0] - st.mean(bars)) / st.pstdev(bars)
        self.assertEqual(C.build_ccy("GBP", rows(WEEKLY, wave))["lf_z"], round(max(min(want, 3), -3), 2))
        self.assertEqual(C.WIN["fx"] * C.BARS_PER_WEEK, 780)
        self.assertEqual(C.WIN["XAG"] * C.BARS_PER_WEEK, 520)

    def test_report_in_force_never_looks_ahead(self):
        d = [date(2026, 12, 14), date(2026, 12, 16), date(2026, 12, 21)]
        self.assertEqual(C.daily_bars(d, [1, 2, 3], date(2026, 12, 21), 7), [None, 1, 1, 2, 2, 2, 3][-7:])
        self.assertEqual(C.daily_bars(d, [1, None, 3], date(2026, 12, 18), 3), [1, 1, 1])
        self.assertIsNone(C.daily_bars(d, [1, 2, None], date(2026, 12, 21), 3)[-1])

    def test_changes_are_calendar_days(self):
        d = [date(2026, 11, 17), date(2026, 11, 24), date(2026, 12, 14), date(2026, 12, 16), date(2026, 12, 21)]
        self.assertEqual(C.delta_days(d, [10, 20, 30, 40, 50], 28), 40)     # en vigor el 23-nov: el informe del 17
        self.assertIsNone(C.delta_days(d, [10, 20, 30, 40, 50], 91))

    def test_history_is_trimmed_by_time_not_by_count(self):
        many = rows(sorted(WEEKLY + [d + dt.timedelta(days=2) for d in WEEKLY[:-1]]), wave)
        self.assertEqual(len(C.trim_history(many)), len(many))
        old = rows([START - dt.timedelta(weeks=5)] + WEEKLY, wave)
        self.assertEqual(len(C.trim_history(old)), len(WEEKLY))

    def test_metal_keeps_its_own_window(self):
        m = C.build_metal("XAG", rows(WEEKLY, wave))
        self.assertEqual(m["window_weeks"], 104)


class OfficialCalendar(unittest.TestCase):
    """https://www.cftc.gov/MarketReports/CommitmentsofTraders/ReleaseSchedule/index.htm (leído el 24-dic-2026)."""

    @classmethod
    def setUpClass(cls):
        def load(n, k):
            with open(ROOT / "sources" / n, encoding="utf-8") as fh:
                return {r[k]: r for r in csv.DictReader(fh)}
        cls.rule, cls.param = load("freshness_rules.csv", "rule_id")["COT"], load("freshness_params.csv", "rule_id")["COT"]
        cls.cals = SC.load_calendars(str(ROOT)) if hasattr(SC, "load_calendars") else None

    def released(self, a, b):
        d, out = a, []
        while d <= b:
            if FR.is_publication_day(self.rule, self.param, "US", self.cals, d):
                out.append(d)
            d += dt.timedelta(days=1)
        return out

    def test_december_2026_and_january_2027(self):
        got = self.released(date(2026, 12, 16), date(2027, 1, 29))
        self.assertEqual(got, [date(2026, 12, x) for x in (16, 18, 23, 30)] + [date(2027, 1, x) for x in (4, 6, 8, 13, 15, 20, 22, 27, 29)])

    def test_the_expected_position_date(self):
        def exp(stamp):
            now = datetime.strptime(stamp, "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
            return FR.publications(self.rule, self.param, "US", "America/New_York", self.cals, now)[0][0]
        self.assertEqual(exp("2026-12-23T21:05Z"), date(2026, 12, 21))
        self.assertEqual(exp("2026-12-29T12:00Z"), date(2026, 12, 21))      # el 25 no hay informe: no es un retraso
        self.assertEqual(exp("2026-12-30T21:05Z"), date(2026, 12, 28))
        self.assertEqual(exp("2027-01-04T21:05Z"), date(2026, 12, 30))


if __name__ == "__main__":
    unittest.main()
