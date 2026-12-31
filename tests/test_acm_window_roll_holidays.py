"""Guard _acm_window_roll en g8step.py: ventana móvil de 5 años con festivos (1.249 → 1.247).

Regresión real del 31-dic-2026 (run 52881802787): USD publicado con 1.249 filas (2021-12-27..2026-12-24)
y cálculo nuevo con 1.247 filas (2022-01-03..2026-12-30), saliendo solo las 5 filas viejas del 27 al 31-dic-2021.
Falla con el código anterior (len(n.rows) < len(o.rows)) y pasa con el arreglo sin relajar el resto de guardas.
"""
import datetime as dt
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts", "tools"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import g8step  # noqa: E402

ACM_HDR = "DATE,Y10_FIT,RNY10,TP10,QUALITY\n"


def _usd_dates_1249():
    """Construye 1.249 fechas hábiles reales desde 2021-12-27 hasta 2026-12-24,
    incluyendo explícitamente 2021-12-27..2021-12-31 y 2022-01-03."""
    prefix = [dt.date(2021, 12, d) for d in (27, 28, 29, 30, 31)]
    tail = [dt.date(2026, 12, 24)]
    cur = dt.date(2022, 1, 3)
    end = dt.date(2026, 12, 23)
    middle = []
    while cur <= end:
        if cur.weekday() < 5:
            middle.append(cur)
        cur += dt.timedelta(days=1)
    # 5 + len(middle) + 1 = 1303; quitamos 54 festivos espaciados en el tramo intermedio (sin tocar extremos)
    # para cuadrar exactamente las 1.249 filas publicadas de ACM_G8_USD.csv.
    need_middle = 1249 - len(prefix) - len(tail)
    drop_n = len(middle) - need_middle
    step = len(middle) // (drop_n + 1)
    drop_idx = {step * (i + 1) for i in range(drop_n)}
    kept_middle = [d for i, d in enumerate(middle) if i not in drop_idx]
    dates = prefix + kept_middle + tail
    assert len(dates) == 1249
    assert dates[0] == dt.date(2021, 12, 27)
    assert dates[5] == dt.date(2022, 1, 3)
    assert dates[-1] == dt.date(2026, 12, 24)
    return dates


def _csv(dates):
    lines = [ACM_HDR]
    for d in dates:
        lines.append(f"{d.strftime('%Y%m%d')},4.9690,3.6331,1.3359,ACM_K3_540m\n")
    return "".join(lines)


class AcmWindowRollHolidays(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="acm_roll_")
        self.old_dates = _usd_dates_1249()
        self.new_dates = self.old_dates[5:] + [
            dt.date(2026, 12, 28),
            dt.date(2026, 12, 29),
            dt.date(2026, 12, 30),
        ]
        assert len(self.old_dates) == 1249
        assert len(self.new_dates) == 1247

    def tearDown(self):
        shutil.rmtree(self.t)

    def _pair(self, old_txt, new_txt, name="ACM_G8_USD.csv"):
        old_dir = os.path.join(self.t, "old")
        new_dir = os.path.join(self.t, "new")
        os.makedirs(old_dir, exist_ok=True)
        os.makedirs(new_dir, exist_ok=True)
        old_p = os.path.join(old_dir, name)
        new_p = os.path.join(new_dir, name)
        with open(old_p, "w", encoding="utf-8") as fh:
            fh.write(old_txt)
        with open(new_p, "w", encoding="utf-8") as fh:
            fh.write(new_txt)
        return old_p, new_p

    def test_holiday_window_roll_1249_to_1247_accepted(self):
        old_p, new_p = self._pair(_csv(self.old_dates), _csv(self.new_dates))
        self.assertIsNone(g8step.validate(old_p, new_p))

    def test_interior_gap_still_rejected(self):
        gapped = [d for d in self.new_dates if d != self.new_dates[500]]
        old_p, new_p = self._pair(_csv(self.old_dates), _csv(gapped))
        why = g8step.validate(old_p, new_p)
        self.assertIsNotNone(why)
        self.assertIn("ACM_G8 recorte", why)

    def test_max_date_regression_still_rejected(self):
        regressed = self.old_dates[:-1]
        old_p, new_p = self._pair(_csv(self.old_dates), _csv(regressed))
        why = g8step.validate(old_p, new_p)
        self.assertIsNotNone(why)
        self.assertIn("retrocede", why)

    def test_sudden_loss_of_five_year_history_rejected(self):
        truncated = self.old_dates[60:] + [
            dt.date(2026, 12, 28),
            dt.date(2026, 12, 29),
            dt.date(2026, 12, 30),
        ]
        old_p, new_p = self._pair(_csv(self.old_dates), _csv(truncated))
        why = g8step.validate(old_p, new_p)
        self.assertIsNotNone(why)
        self.assertIn("ACM_G8 recorte", why)

    def test_same_day_rerun_with_fewer_rows_still_rejected_by_validate(self):
        same_max = self.old_dates[1:]
        old_p, new_p = self._pair(_csv(self.old_dates), _csv(same_max))
        why = g8step.validate(old_p, new_p)
        self.assertIsNotNone(why)
        self.assertTrue(g8step._acm_same_day_rerun(old_p, new_p))


if __name__ == "__main__":
    unittest.main()
