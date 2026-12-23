"""Guardas de g8step: excepción estrecha _FFILL en ACM_G8_*.csv. Offline, sin red."""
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
GBP_OLD = (
    ACM_HDR
    + "20261202,5.2034,3.3793,1.8241,ACM_K3_419m\n"
    + "20261203,5.2079,3.3828,1.8251,ACM_K3_419m\n"
    + "20261204,5.1358,3.372,1.7638,ACM_K3_419m\n"
    + "20261207,5.107,3.3414,1.7656,ACM_K3_419m_FFILL\n"
    + "20261208,5.0776,3.3599,1.7177,ACM_K3_419m_FFILL\n"
    + "20261216,4.9591,3.1346,1.8246,ACM_K3_419m_FFILL\n"
)
GBP_NEW_NO_FFILL = (
    ACM_HDR
    + "20261202,5.2034,3.3793,1.8241,ACM_K3_419m\n"
    + "20261203,5.2079,3.3828,1.8251,ACM_K3_419m\n"
    + "20261204,5.1358,3.372,1.7638,ACM_K3_419m\n"
)
GBP_OLD_INTERIOR_FFILL = (
    ACM_HDR
    + "20261202,5.2034,3.3793,1.8241,ACM_K3_419m\n"
    + "20261203,5.2079,3.3828,1.8251,ACM_K3_419m_FFILL\n"
    + "20261204,5.1358,3.372,1.7638,ACM_K3_419m\n"
)
GBP_NEW_DROP_INTERIOR_FFILL = (
    ACM_HDR
    + "20261202,5.2034,3.3793,1.8241,ACM_K3_419m\n"
    + "20261204,5.1358,3.372,1.7638,ACM_K3_419m\n"
)
GBP_DROP_REAL = (
    ACM_HDR
    + "20261202,5.2034,3.3793,1.8241,ACM_K3_419m\n"
    + "20261204,5.1358,3.372,1.7638,ACM_K3_419m\n"
)
BILL_OLD = "DATE,CLOSE\n20261215,4.1\n20261216,4.2\n"
BILL_REGRESS = "DATE,CLOSE\n20261215,4.1\n"


class AcmFfillGuard(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.data = os.path.join(self.t, "data")
        os.makedirs(self.data)

    def tearDown(self):
        shutil.rmtree(self.t)

    def _write(self, name, text):
        path = os.path.join(self.data, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    def _reconcile(self, name, old, new):
        path = self._write(name, old)
        guard = g8step.Guard(self.data)
        try:
            self._write(name, new)
            restored, unrestorable, kept = guard.reconcile("OK")
        finally:
            guard.close()
        with open(path, encoding="utf-8") as fh:
            body = fh.read()
        return path, body, restored, unrestorable, kept

    def _pair(self, name, old, new):
        old_dir = os.path.join(self.t, "old")
        new_dir = os.path.join(self.t, "new")
        os.makedirs(old_dir, exist_ok=True)
        os.makedirs(new_dir, exist_ok=True)
        old_p = os.path.join(old_dir, name)
        new_p = os.path.join(new_dir, name)
        with open(old_p, "w", encoding="utf-8") as fh:
            fh.write(old)
        with open(new_p, "w", encoding="utf-8") as fh:
            fh.write(new)
        return old_p, new_p

    def test_acm_gbp_drop_trailing_ffill_accepted(self):
        old_p, new_p = self._pair("ACM_G8_GBP.csv", GBP_OLD, GBP_NEW_NO_FFILL)
        self.assertIsNone(g8step.validate(old_p, new_p))
        _, body, restored, unrestorable, kept = self._reconcile(
            "ACM_G8_GBP.csv", GBP_OLD, GBP_NEW_NO_FFILL)
        self.assertEqual(body, GBP_NEW_NO_FFILL)
        self.assertEqual(restored, [])
        self.assertEqual(unrestorable, [])
        self.assertEqual(kept, ["ACM_G8_GBP.csv"])
        self.assertNotIn("_FFILL", body)
        self.assertIn("20261204,", body)
        self.assertNotIn("20261216,", body)

    def test_acm_gbp_drop_interior_ffill_accepted(self):
        old_p, new_p = self._pair("ACM_G8_GBP.csv", GBP_OLD_INTERIOR_FFILL, GBP_NEW_DROP_INTERIOR_FFILL)
        self.assertIsNone(g8step.validate(old_p, new_p))
        _, body, restored, _, kept = self._reconcile(
            "ACM_G8_GBP.csv", GBP_OLD_INTERIOR_FFILL, GBP_NEW_DROP_INTERIOR_FFILL)
        self.assertEqual(body, GBP_NEW_DROP_INTERIOR_FFILL)
        self.assertEqual(restored, [])
        self.assertEqual(kept, ["ACM_G8_GBP.csv"])

    def test_acm_gbp_drop_real_row_rejected_and_restored(self):
        old_p, new_p = self._pair("ACM_G8_GBP.csv", GBP_NEW_NO_FFILL, GBP_DROP_REAL)
        why = g8step.validate(old_p, new_p)
        self.assertIsNotNone(why)
        _, body, restored, _, kept = self._reconcile(
            "ACM_G8_GBP.csv", GBP_NEW_NO_FFILL, GBP_DROP_REAL)
        self.assertEqual(body, GBP_NEW_NO_FFILL)
        self.assertEqual(kept, [])
        self.assertEqual(len(restored), 1)
        self.assertEqual(restored[0]["file"], "ACM_G8_GBP.csv")
        self.assertEqual(restored[0]["action"], "restaurado")

    def test_acm_gbp_drop_real_tail_rejected_and_restored(self):
        old = GBP_NEW_NO_FFILL
        new = ACM_HDR + "20261202,5.2034,3.3793,1.8241,ACM_K3_419m\n20261203,5.2079,3.3828,1.8251,ACM_K3_419m\n"
        _, body, restored, _, kept = self._reconcile("ACM_G8_GBP.csv", old, new)
        self.assertEqual(body, old)
        self.assertEqual(kept, [])
        self.assertIn("retrocede", restored[0]["reason"])

    def test_non_acm_max_date_regression_rejected_and_restored(self):
        old_p, new_p = self._pair("GBP_BILL_6M.csv", BILL_OLD, BILL_REGRESS)
        why = g8step.validate(old_p, new_p)
        self.assertIsNotNone(why)
        self.assertIn("retrocede", why)
        _, body, restored, _, kept = self._reconcile("GBP_BILL_6M.csv", BILL_OLD, BILL_REGRESS)
        self.assertEqual(body, BILL_OLD)
        self.assertEqual(kept, [])
        self.assertEqual(restored[0]["file"], "GBP_BILL_6M.csv")
        self.assertIn("retrocede", restored[0]["reason"])

    def test_acm_malformed_csv_still_rejected(self):
        old_p, bad = self._pair(
            "ACM_G8_GBP.csv", GBP_OLD,
            'DATE,Y10_FIT,RNY10,TP10,QUALITY\n20261204,5.1,3.3,1.7,"sin cierre\n')
        why = g8step.validate(old_p, bad)
        self.assertIsNotNone(why)
        self.assertIn("CSV mal formado", why)

    def test_acm_ffill_drop_rejected_if_new_still_has_ffill(self):
        leftover = (
            ACM_HDR
            + "20261202,5.2034,3.3793,1.8241,ACM_K3_419m\n"
            + "20261203,5.2079,3.3828,1.8251,ACM_K3_419m\n"
            + "20261204,5.1358,3.372,1.7638,ACM_K3_419m_FFILL\n"
        )
        old_p, new_p = self._pair("ACM_G8_GBP.csv", GBP_OLD, leftover)
        why = g8step.validate(old_p, new_p)
        self.assertIsNotNone(why)
        self.assertIn("retrocede", why)


    def test_acm_rolling_window_prefix_drop_accepted(self):
        old = (
            ACM_HDR
            + "20211223,4.9000,3.6000,1.3000,ACM_K3_540m\n"
            + "20211224,4.9100,3.6100,1.3000,ACM_K3_540m\n"
            + "20261221,4.9519,3.6455,1.3064,ACM_K3_540m\n"
        )
        new = (
            ACM_HDR
            + "20211224,4.9100,3.6100,1.3000,ACM_K3_540m\n"
            + "20261221,4.9519,3.6455,1.3064,ACM_K3_540m\n"
            + "20261222,4.9600,3.6500,1.3100,ACM_K3_540m\n"
        )
        old_p, new_p = self._pair("ACM_G8_USD.csv", old, new)
        self.assertIsNone(g8step.validate(old_p, new_p))
        _, body, restored, unrestorable, kept = self._reconcile("ACM_G8_USD.csv", old, new)
        self.assertEqual(body, new)
        self.assertEqual(restored, [])
        self.assertEqual(unrestorable, [])
        self.assertEqual(kept, ["ACM_G8_USD.csv"])

    def test_acm_interior_real_drop_rejected_even_when_max_advances(self):
        old = (
            ACM_HDR
            + "20211223,4.9000,3.6000,1.3000,ACM_K3_540m\n"
            + "20211224,4.9100,3.6100,1.3000,ACM_K3_540m\n"
            + "20261221,4.9519,3.6455,1.3064,ACM_K3_540m\n"
        )
        new = (
            ACM_HDR
            + "20211223,4.9000,3.6000,1.3000,ACM_K3_540m\n"
            + "20261221,4.9519,3.6455,1.3064,ACM_K3_540m\n"
            + "20261222,4.9600,3.6500,1.3100,ACM_K3_540m\n"
        )
        old_p, new_p = self._pair("ACM_G8_USD.csv", old, new)
        why = g8step.validate(old_p, new_p)
        self.assertIsNotNone(why)
        self.assertIn("ACM_G8 recorte", why)

    def test_acm_prefix_drop_with_fewer_rows_rejected(self):
        old = (
            ACM_HDR
            + "20211222,4.8900,3.5900,1.3000,ACM_K3_540m\n"
            + "20211223,4.9000,3.6000,1.3000,ACM_K3_540m\n"
            + "20261221,4.9519,3.6455,1.3064,ACM_K3_540m\n"
        )
        new = (
            ACM_HDR
            + "20261221,4.9519,3.6455,1.3064,ACM_K3_540m\n"
            + "20261222,4.9600,3.6500,1.3100,ACM_K3_540m\n"
        )
        old_p, new_p = self._pair("ACM_G8_USD.csv", old, new)
        why = g8step.validate(old_p, new_p)
        self.assertIsNotNone(why)
        self.assertIn("ACM_G8 recorte", why)


if __name__ == "__main__":
    unittest.main()
