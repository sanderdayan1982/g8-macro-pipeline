"""t403u: la copia vps/g8-port-run.timer es el blob de g8-macro-data #81 (head 44dce435)."""
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Blob de infra/vps/systemd/g8-port-run.timer en g8-macro-data #81, head 44dce435.
# COT-2X · orden expresa de Sander 24-dic-2026 («SI, ARREGLALO Y PON AL DIA EL COT»): dos informes por semana, se añaden mié 21:05 y jue 09:05. Blob cfa0a8c1 → 17df7e2a.
BLOB_G8_MACRO_DATA_81 = "17df7e2a44bb7276ae15d3d0024404b2e0af4c91"


class PortRunTimerBlob(unittest.TestCase):
    def test_vps_copy_blob_matches_g8_macro_data_pr81(self):
        path = ROOT / "vps" / "g8-port-run.timer"
        blob = subprocess.check_output(
            ["git", "hash-object", str(path)],
            cwd=str(ROOT),
        ).decode().strip()
        self.assertEqual(blob, BLOB_G8_MACRO_DATA_81)


if __name__ == "__main__":
    unittest.main()
