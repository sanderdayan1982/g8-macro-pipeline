# Acta — tests con fechas rodantes frente a `data/` vivo (22-dic-2026)

Sin cambios de metodología, umbrales, `rule_version` ni fórmulas. No se modifica ningún fichero bajo `data/`.

## Hallazgo

1. **Validate (smoke)** `run 51087633923` en `main` (`df1c0b78`) falló en
   `tests/test_agent_nzd_cme_brief.py` · `LivePreserveCli.test_cli_restores_null_options_from_repo_public_surface`:
   `AssertionError: '2026-12-21' != '2026-12-18'`. El test fijaba `2026-12-18`. En CI, `private_data.py pull --rows …,6,…`
   deja `data/OPTIONS_SURFACE.json` (sesión **2026-12-21**); `preserve_brief_options_asof` prefiere esa superficie
   privada sobre `data/public/CME_OPTIONS_SURFACE_public.json`. El `as_of` público versionado pasó después a
   **2026-12-21** (`c89a01c72`).
2. El mismo fichero fijaba `CME_C1_public.json` `as_of == "2026-12-18"`; el publicado está en **2026-12-21**.
3. Auditoría del resto de `tests/`: `tests/test_agent_fred_fallbacks.py` lee `data/US_BILL_*.csv` y `data/SOFR.csv`
   vivos con reloj fijo `2026-12-19` y, en bills, `extra_day = "20261218"`. Con `SOFR.csv` en **20261221**,
   `test_sofr_fred_403_uses_nyfed` queda en `REGRESSION_BLOCKED` (`src_max` 20261218 < `repo_max` 20261221).
   El resto de fechas `2026-…` en `tests/` son fixtures sintéticas, snapshots congelados (`frozen_data` / `ed9ed64`)
   o hechos históricos (excepciones CME, evidencia de tipos), no `as_of` rodante del árbol vivo.

## Decisión

- Los tests que leen proyecciones públicas CME validan `as_of` como `YYYY-MM-DD` (`date.fromisoformat`) y comparan
  el brief restaurado con ese valor vivo. El CLI de restore oculta `OPTIONS_SURFACE.json` en el subproceso para
  ejercitar de verdad la superficie pública del repo.
- Los fallbacks FRED derivan el reloj y el día extra del último dato vivo (`YYYYMMDD` válido); no se ancla una fecha
  de sesión.
- Fixtures sintéticas intactas. `data/` intacto.

## Sin cambios

Fórmulas, calibraciones, umbrales, ventanas z, ACM, s01b, factor USD, scrapers, dashboard.

## Pruebas

- `python3 -m unittest tests.test_agent_nzd_cme_brief tests.test_agent_fred_fallbacks`
- No se relanza la suite de red de ~13 min en este entorno; GitHub Actions corre `validate_smoke.sh` en el PR.

## Siguiente

La siguiente actualización diaria/intradía de `as_of` o del último SOFR/bill no debe volver a romper estos tests.
