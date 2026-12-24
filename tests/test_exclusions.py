# Acta FREQUENCY_CEILING_20261005: only build_book removes prohibited quarterly fallback; all signal functions unchanged.
# Acta FRESHNESS_COMPLETION_20261004: policy presentation ignores not-yet-effective rows; no signal/model change.
"""Exclusiones y componentes intactos: opciones CME / Databento / S01B (F6 pendiente) / motor de alertas actual /
factor USD. Deben seguir byte a byte como en main ed9ed64 y no importar g8common.
Acta F1 (OWNER 17-oct): dashboard_alerts.py — limpiar histéresis de varianza cero,
numeración 00–07 y retirar gate FFVA. ACTA_F1_CIERRE_PENDIENTES.md documenta la nueva huella.
Acta P-1 (autorizada 1-oct): dashboard_alerts.py v2.6 — nueva huella (regla de coherencia tipo a un día ↔ oficial).
Acta P-3 opción A (autorizada 1-oct): dashboard_alerts.py (flag «TP curva arrastrada (ffill)») y s01b.py (quality_ok ignora
el sufijo _FFILL; emisión idéntica) — nuevas huellas.
Acta P-10 (autorizada 6-oct): dashboard_alerts.py — CHF REAL ex post (nom − IPC a/a BFS), BE = IPC a/a etiquetado.
Acta P-9 (autorizada 6-oct): dashboard_alerts.py — TP con más de un mes o CHF congelado → «TP NO DISPONIBLE».
Acta P-8 (autorizada 1-oct): s01b.py v1.3.3 y dashboard_alerts.py — contexto/§00 con la estimación diaria AUD
(EST_AUD_V1), etiquetada; detector, señal, z y alertas intactos — nuevas huellas.
Acta P-7 (autorizada 1-oct): cme_options.yml — solo el push final, con reintento (scripts/tools/git_push_retry.sh).
Lote 3B (autorizado 24-sep): los descargadores del Mac (fetch_nzd_b2, fetch_chf_snb) dejan de estar congelados.
Acta U3 (OWNER 18-oct): dashboard_alerts.py — festivos G8 2025 y coherencia QUALITY REVIEW con panel de validación de metales."""
import hashlib
import os
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
# re-congelado SALUD-1: orden t186u (Sander, 15-nov-2026) — cme_options_collector.py y cme_options.yml
# t491u · orden expresa de Sander 5-dic-2026: cme_options_collector.py se descongela solo para registrar la sesión 2026-12-03 como incompleta (OI no publicado por la fuente); umbral y cordura intactos. Hash ba50e4b3 → 8610fe47.
FROZEN = [('scripts/cme_options_collector.py', '8610fe47dd93c8159c7894205e61939795b078b21f8e8d6e33112818819fa63d'), ('scripts/build_options_summary.py', 'f0fdf61d1047d3d899b5037f3047dc194329b4a4d5de42b59bed1346e304e019'), ('.github/workflows/cme_options.yml', '522085a1b0280031dc322615981d86785206fac53bd220a947938d0281cb1282'),  # t431u · orden expresa de Sander 30-nov-2026: cme_options.yml se descongela solo para quitar el trigger schedule; el dispatcher del VPS es el único escritor. Sin cambio del colector. Hash 1d249e64 → 522085a1.
          ('scripts/dashboard_alerts.py', '61a22cc27cf6ee1fcc2d6bff161caceb69c253783a0f56b9339981ae5ba1a2e5'),  # TELEGRAM · orden expresa de Sander 24-dic-2026 («TAMBIEN DEBES REPARAR ESTO , TODO EL SISTEMA DEBE ESTAR ALINEADO»): dashboard_alerts.py se descongela solo para el texto: metales con régimen no válido y banda candidata del factor; umbrales, avisos y método sin cambio. Hash fefd4019 → 61a22cc2.  # antes: LOTE1 · orden expresa de Sander 24-dic-2026 («te doy permiso para los 4 permisos»): dashboard_alerts.py se descongela solo para (1) quitar el ruido binario antes de los umbrales de §02 y (2) publicar la fecha de tipos más vieja; umbrales y método sin cambio. Hash 9fa220df → fefd4019.  # antes: t417u · orden expresa de Sander 29-nov-2026: dashboard_alerts.py se descongela solo para formatear como NA un floor sin dato (last=None); sin cambio de método. Hash 5b2ff39a → 9fa220df.
          ('scripts/s01b.py', '0c43d6dd54677974bf4ffde880de049396f4b0d9cdd1c6e39964d796ef132ee5'), ('scripts/usd_factor.py', 'd96bbaa366637a5d1238eac2af1e03096561ff63d92fc3bc246919bad804d3d3'), ('scripts/book_risk.py', '78514c2daa319d08454a99dae8225f7c2208da1fcd34cab13eb2547d72ef9d50')]


class Exclusions(unittest.TestCase):
    def test_untouched(self):
        for f, h in FROZEN:
            with open(os.path.join(ROOT, f), "rb") as fh:
                self.assertEqual(hashlib.sha256(fh.read()).hexdigest(), h, f)

    def test_options_and_databento_do_not_import_common_modules(self):
        for f in ("scripts/cme_options_collector.py", "scripts/build_options_summary.py"):   # A4: colector de futuros retirado
            self.assertNotIn("g8common", open(os.path.join(ROOT, f), encoding="utf-8").read(), f)


if __name__ == "__main__":
    unittest.main()
