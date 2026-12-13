"""t694u (orden de Sander 13-dic-2026): el job nzd-b2 del VPS publica también ODR, ORRF y los swaps NZD del mismo libro B2
(por Series Id, opcionales: su ausencia no bloquea la familia NZ-B2). mesa-macro-fx los lee de data/ (la RBNZ da 403 al runner)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "mac"))

NEW = {"INM.DD1.N": "NZD_ODR_RBNZ.csv", "INM.DD2.N": "NZD_ORRF_RBNZ.csv", "INM.DS01.NZZC": "NZD_SWAP_1Y.csv",
       "INM.DS02.NZZC": "NZD_SWAP_2Y.csv", "INM.DS10.NZZC": "NZD_SWAP_10Y.csv", "INM.DS61.NZZC": "NZD_SWAP_2_10_BPS.csv"}


class SwapsCorridor(unittest.TestCase):
    def test_series_ids_pinned(self):
        import fetch_nzd_b2 as B2
        for sid, f in NEW.items():
            self.assertEqual(B2.OPTIONAL_BY_ID.get(sid), f)
        self.assertEqual(B2.OPTIONAL_BY_ID.get("INM.DP1.N"), "NZD_OCR_RBNZ.csv")
        for sid in NEW:
            self.assertNotIn(sid, B2.SERIES_MAP)  # opcionales, nunca obligatorias

    def test_publisher_optional_and_plausibility(self):
        import fnmatch
        import push_nzd_to_github as PUB
        fam = [f for f in PUB.FAMILIES if f[0] == "NZ-B2"][0]
        for f in NEW.values():
            self.assertTrue(any(fnmatch.fnmatch(f, p) for p in fam[1]), f)
            self.assertNotIn(f, fam[2])
        self.assertNotIn("NZD_SWAP_2_10_BPS.csv", PUB.SIBLING_ROW)  # pb: nunca con límites en %
        self.assertEqual(PUB.SIBLING_ROW["NZD_ORRF_RBNZ.csv"], "NZD_CASH_ON.csv")

    def test_vps_owned_paths_cover_new_files(self):
        sys.path.insert(0, str(ROOT / "vps"))
        import fnmatch
        import vps_git_push as P
        for f in NEW.values():
            self.assertTrue(any(fnmatch.fnmatch("data/" + f, p) for p in P.NZD_B2_OWNED), f)


if __name__ == "__main__":
    unittest.main()
