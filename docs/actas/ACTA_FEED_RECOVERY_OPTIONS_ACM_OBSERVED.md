# Acta — feed_recovery `as_of.options` y ACM sin arrastre diario (22-dic-2026)

Consulta de fuentes primarias: **2026-12-22**. OK del propietario en el chat: preservar `as_of.options` en `feed_recovery.yml` y eliminar el `ffill` cosmético del panel diario de `acm_g8.py`. Sin cambios de fórmulas ACM, umbrales, votos, s01b ni factor USD.

## Hallazgo

1. **`brief.as_of.options`** — el commit `9b2a6ebe6` (`chore: verified feed recovery and dashboard snapshots`, 2026-12-22T04:32:41Z) dejó `as_of.options = null` y tres notas `DQM · OPTIONS_SURFACE.json ilegible`. El intradía siguiente (`9437de521`, 05:11:39Z) restauró `2026-12-18`. Causa: `feed_recovery.yml` llamaba a `refresh_brief_snapshot.py` sin el pull privado `6,11,12` ni `preserve_brief_options_asof.py`. `OPTIONS_SURFACE.json` está en `.gitignore`.
2. **ACM diario arrastrado** — `data/ACM_G8_GBP.csv` última fila real `20261204`; desde `20261207` QUALITY `ACM_K3_419m_FFILL` hasta `20261216`. `data/GBP_BILL_6M.csv` termina el `20261204`. `data/ACM_G8_AUD.csv` filas `20261217`/`18`/`21` con `_FFILL`; `AUD_NOM_2Y.csv` termina el `2026-12-16` y las letras F1 llegan al `20261221`. El panel diario hacía `raw.ffill(limit=FFILL_LIMIT).dropna()`.

## Verificación en fuente primaria (2026-12-22)

| Serie | URL | Resultado |
|---|---|---|
| BoE curva nominal | https://www.bankofengland.co.uk/-/media/boe/files/statistics/yield-curves/latest-yield-curve-data.zip | Hoja `4. spot curve`: 0.5Y último valor **2026-12-04 = 4.31947**. 2026-12-07 … 2026-12-17 vacíos. Libro fechado 2026-12-18. Página: https://www.bankofengland.co.uk/statistics/yield-curves |
| RBA F2 daily 2Y | https://www.rba.gov.au/statistics/tables/xls/f02d.xlsx | `FCMYGBAG2D` último **2026-12-16 = 4.465**. Publication date 2026-12-18. Índice: https://www.rba.gov.au/statistics/tables/ |

Los CSV del repo coinciden con esas fechas oficiales. No se imputa ningún hueco.

## Decisión

1. **`feed_recovery.yml`**: mismo patrón que `intraday_fetch.yml` — pull privado `6,11,12`, `public-alerts`, `preserve_brief_options_asof.py`, y `git reset` de `data/alerts/private`. `refresh_brief_snapshot.py` no cambia.
2. **`scripts/acm_g8.py`**: `build_daily_panel` pasa a `raw.dropna()`. Un tenor NaN elimina la fecha. No hay filas `_FFILL` nuevas. `tag_ffill` se conserva para leer CSV históricos. El panel de historia (`build_hist_panel`) mantiene `ffill(limit=FFILL_LIMIT)` porque alimenta la estimación Stage 1; tocarlo cambiaría la muestra mensual y la matemática.
3. **Hash**: SHA-256 anterior `7034ee9a2b5ac065ff51fe9044c1e752b2a4650dc6ab3bab29105299a67b435b` → nuevo `64ca6923040050676d4f4782b7d72003a2e43e78a894b20ac7e7265000f9615f`. No había un pin de test del hash de `acm_g8.py` (solo `acm_engine_sha256` en logs write-once de s01b, que no se reescriben). El pin nuevo vive en `tests/test_feed_recovery_acm_observed.py`.

## Sin cambios

`ns_fit_panel`, `acm_estimate`, `affine_yields`, `factors_from_yields`, umbrales, votos, `s01b.py`, `dashboard_alerts.py`, factor USD. No se rellenan CSV a mano.

## Pruebas

- `tests/test_feed_recovery_acm_observed.py`: contrato del workflow; hueco NaN sin fechas posteriores; matemática ACM bit-a-bit en fechas completas; hash nuevo.
- `tests/test_p3_acm_ffill.py`, `tests/test_a3_shadow.py`, `tests/test_source_recovery.py`.
- Suite completa y `validate_smoke.sh`.
- Arrastre de suite ya en `main`: `tests/test_agent_nzd_cme_brief.py` seguía exigiendo `as_of` `2026-12-17` en `CME_C1_public.json` y `CME_OPTIONS_SURFACE_public.json`; los ficheros publicados están en `2026-12-18`. Se actualiza solo esa fecha para que la suite pase.

## Siguiente

La próxima pasada `acm_g8.py` (daily / LATE) reescribe `ACM_G8_*.csv` solo con fechas de curva completa. El siguiente `feed_recovery` no debe publicar `as_of.options = null`.
