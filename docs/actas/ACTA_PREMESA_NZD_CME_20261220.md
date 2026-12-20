# Acta — NZD_OCR evidencia y CME C1 / brief intradía (20-dic-2026)

Consulta de fuentes primarias: **2026-12-20**. Sin cambios de metodología, umbrales, `rule_version` ni fórmulas.

## Hallazgo

1. **NZD_OCR** — `LATE` / `EVIDENCE_EXPIRED`. `sources/policy_evidence.json` caducó el **2026-12-19T21:02:00Z**.
   La serie `data/NZD_OCR.csv` sigue en **3,0000** al **2026-12-17**. El OCR en sí no está atrasado: caducó la
   verificación oficial de 7 días. PR #194 renovó CH/AU y dejó NZD para esta pasada.
2. **CME_C1_public.json** — `brief.json` (`doctor_summary`) lo marca `UNAVAILABLE` con `as_of` **2026-12-17**.
   El origen privado `CME_OPTIONS_C1_shadow.json` no tiene campo `status`: usa `mode: SHADOW` y, por divisa,
   `map_status` (`READABLE`, `THIN_ONE_SIDED`, `NO_CME_OPTIONS`). `cme_public_projection.py` solo consideraba
   `status == "OK"`; al no haber ningún `OK`, escribía `UNAVAILABLE` aunque la sesión estuviera publicada.
   `CME_OPTIONS_SURFACE_public.json` y `CME_FXVOL_public.json` de la misma sesión sí salen disponibles.
3. **brief.as_of.options** — cada commit `chore: intraday official feeds` lo deja en `null`
   (p. ej. `ec9fd309c` 2026-12-19T23:00:01Z). `daily_update` lo restaura a `2026-12-17` porque hace
   `private_data.py pull` de `OPTIONS_SURFACE.json`. `intraday_fetch.yml` regeneraba el brief sin ese pull;
   `dashboard_alerts.py` lee `OPTIONS_SURFACE.json` (gitignored) y, al faltar, escribe `null`.

Huecos genuinos **no tocados**: `GBP_BILL_6M`, `CAD_NOM_2Y`, `RY_G8_CAD`, AUD RBA F2, `NZD_CASH_ON`.

## Verificación en fuente primaria (2026-12-20)

| Serie | URL | Resultado |
|---|---|---|
| NZ OCR | https://www.rbnz.govt.nz/monetary-policy/about-monetary-policy/the-official-cash-rate | OCR **3.0 %**. Updated 2:00pm, 09 Dec 2026. Next update 2:00pm, 10 Feb 2027. |
| NZ decisión | https://www.rbnz.govt.nz/en/news-and-events/news/2026/12/ocr-increased-by-25-basis-points-to-3-percent | 9-dic-2026: el MPC sube el OCR 25 pb a **3 %**. |
| NZ historial | https://www.rbnz.govt.nz/monetary-policy/monetary-policy-decisions | Última fila: 9 December 2026 · **3.0**. Sin decisión posterior. |
| NZ calendario | https://www.rbnz.govt.nz/news-and-events/how-we-release-information/ocr-decision-dates-and-financial-stability-report-dates-to-feb-2028 | Próxima: **10 February 2027** Monetary Policy Review and OCR. |

`data/NZD_OCR.csv` último cierre 3.0000 coincide con el tipo oficial. `data/manual/policy_decisions.csv` ya recoge
la decisión del 9-dic (efectiva 10-dic).

## Decisión

1. **Evidencia NZD_OCR**: misma convención de 7 días que GB/JP (`d2dcc26c`) y CH/AU (`fc63be7d`). Tipo y
   `effective_on_or_before` sin cambio. `verified_at=2026-12-20T07:20:00Z`, `expires_at=2026-12-27T07:20:00Z`.
   `next_review_at` = 10-feb-2027 14:00 NZDT, ya en el JSON y en `cb_meetings.csv`.
2. **Proyección C1**: si falta `status`, usar `mode` (igual que `private_data.status_entry`). Los `map_status`
   de C1 cuentan como sesión presente. Un origen ausente sigue `UNAVAILABLE`. El fichero público versionado
   pasa de `UNAVAILABLE` a `SHADOW` con el mismo `as_of` y las mismas divisas ya publicadas.
3. **Intradía**: `intraday_fetch.yml` hace el mismo pull privado `6,11,12` que metals/g8_port, proyecta
   brief/state públicos (`public-alerts`) y, si `as_of.options` sigue vacío, restaura la sesión ya publicada
   (`OPTIONS_SURFACE`, proyección pública o brief de HEAD). No se inventa fecha. No se toca `dashboard_alerts.py`
   (huella congelada).

## Sin cambios

Fórmulas de voto, umbrales, señales, ACM, s01b, factor USD, reglas de frescura, `rule_version`. No se imputan
los huecos BoE/BoC/RBA/RBNZ B2. No se rellenan CSV a mano.

## Pruebas

- `tests/test_agent_nzd_cme_brief.py`: ventana de 7 días NZD_OCR; C1 `mode=SHADOW` no sale `UNAVAILABLE`;
  origen ausente sigue `UNAVAILABLE`; restore de `brief.as_of.options`; contrato del workflow intradía.
- `tests/test_f1_cierre.py` (`PolicyRenewal`), `tests/test_a5_cb_calendar.py`, `tests/test_cme_fxvol_public_calendar.py`,
  `tests/test_agent_doctor_cme_public.py`, `tests/test_p13_intraday_retry.py`.
- La suite completa y `validate_smoke.sh` las corre GitHub Actions en el PR.

## Siguiente

Tras integrar, la siguiente pasada `health_monitor` debe dejar `NZD_OCR` en `VERIFIED_POLICY`. El siguiente
`daily_update` regenerará `CME_C1_public.json` con el proyector corregido. El siguiente `intraday_fetch` no
debe volver a publicar `brief.as_of.options = null`.
