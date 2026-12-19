# Acta — fiabilidad FRED 403, evidencia CH/AU y timeout BFS (19-dic-2026)

Consulta de fuentes primarias: **2026-12-19**. Sin cambios de metodología, umbrales, `rule_version` ni fórmulas.

## Hallazgo

Observado en `data/_ingest/health.json` (generado 2026-12-19T17:13:19Z) y en los punteros de Actions:

1. **US_BILL_3M/6M/1Y/2Y** — `ERROR` / `LAST_FETCH_FAILED`, último dato **2026-12-17**.
   `scripts/fetch_us_bills.py` pide FRED `fredgraph.csv` (DGS3MO/DGS6MO/DGS1/DGS2). El 19-dic FRED devolvió **HTTP 403**
   (`FAIL_ACCESS`) a las 00:20, 01:49 y 03:04 WAT (`actions__fetch_us_bills.json`, paso `us_bills` de intradía y diaria).
   El mismo 403 se reprodujo el 19-dic desde este entorno.
2. **SOFR** — `ERROR` / `LAST_FETCH_FAILED`, último dato **2026-12-17**. Mismo 403 de FRED
   (`actions__fetch_sofr.json`, 2026-12-19T00:50:50Z).
3. **CH_POLICY** (dato 2026-12-15) y **AU_POLICY** (dato 2026-12-17) — `LATE` / `EVIDENCE_EXPIRED`.
   `sources/policy_evidence.json` caducó el **2026-12-19T00:15:00Z**. GB y JP se renovaron en `d2dcc26c` el 18-dic
   (`verified_at` + 7 días, fuente = comunicado oficial, calendario oficial).
4. **CHF_CPI_YOY** — `ERROR` / `LAST_FETCH_FAILED`, último mes **2026-11-30** (sigue siendo el último publicado).
   `actions__fetch_chf_cpi.json`: tres timeouts de ~10 s contra
   `https://dam-api.bfs.admin.ch/hub/api/dam/assets?orderNr=cc-e-05.02.08` a las 01:00:50Z; el 4.º reintento no cupo
   (`presupuesto insuficiente`). El tope del paso diario es 120 s. `ingest._get` limitaba el connect a 10 s aunque el
   script pidiera 60/90 s de lectura.

Huecos genuinos **no tocados**: `GBP_BILL_6M` / `ACM_G8_GBP` (BoE 0.5y), `CAD_NOM_2Y` / `RY_G8_CAD` (BoC 16-dic),
AUD RBA F2 16-dic, `NZD_CASH_ON` RBNZ B2 16-dic PROXY.

## Verificación en fuente primaria (2026-12-19)

| Serie | URL | Resultado |
|---|---|---|
| US CMT 3M/6M/1Y/2Y | https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve&field_tdr_date_value=2026 | 2026-12-18: 3M **4.42**, 6M **4.61**, 1Y **4.74**, 2Y **4.81**. CSV anual `daily-treasury-rates.csv/{year}/all?type=daily_treasury_yield_curve`. Solape 2021–2026 vs CSV publicados FRED: **4992** obs., **0** discrepancias. 2026-12-17 coincide con lo publicado (4.40 / 4.60 / 4.73 / 4.81). |
| SOFR | https://markets.newyorkfed.org/api/rates/secured/sofr/last/1.json y `.../search.json?startDate=2021-12-20&endDate=2026-12-19` | Último **2026-12-17 = 4.17**. Solape vs `data/SOFR.csv`: **1246** obs., **0** discrepancias. El 18-dic aún no estaba publicado (SOFR T+1; sábado). |
| CH policy | https://www.snb.ch/en/publications/communication/press-releases-restricted/pre_20261210 | 10-dic-2026: tipo SNB **sin cambio en 0%**. Próxima evaluación: https://www.snb.ch/en/services-events/digital-services/event-schedule → **18-mar-2027 09:30**. Serie `CH_POLICY.csv` último 0.0000. |
| AU policy | https://www.rba.gov.au/media-releases/2026/mr-26-33.html y https://www.rba.gov.au/cash-rate-target-overview.html | 8-dic-2026: cash rate **sin cambio en 4.85%** (efectivo 9-dic). Próxima: https://www.rba.gov.au/schedules-events/board-meeting-schedules.html → **9-feb-2027 14:30**. Serie `AU_POLICY.csv` último 4.8500. |
| CHF CPI | https://dam-api.bfs.admin.ch/hub/api/dam/assets?orderNr=cc-e-05.02.08 → asset **37071044** (embargo 2026-12-02) | Columna `% m-12`, último mes **2026-11-30 = 1.40**, igual que el CSV publicado. |

## Decisión

1. **US bills**: FRED sigue siendo la fuente primaria. Si FRED falla (403 u otro error) o no devuelve filas, se descarga
   la curva par diaria oficial del Tesoro y se extraen `3 Mo` / `6 Mo` / `1 Yr` / `2 Yr`. Mismo esquema OHLCV, mismas
   unidades (%), mismas fechas `YYYYMMDD`. El uso del respaldo queda en el log y como `DEGRADED` en el registro de ingest.
   Si ambas fuentes fallan, se conserva lo publicado y el paso termina en error.
2. **SOFR**: FRED primario. Si falla, API oficial NY Fed
   `https://markets.newyorkfed.org/api/rates/secured/sofr/search.json`. Mismo esquema y unidades. `registry.csv` anota
   el fallback (sin cambiar presupuestos).
3. **Evidencia CH/AU**: misma convención que GB/JP en `d2dcc26c`. Tipo y `effective_on_or_before` sin cambio (hold).
   `verified_at=2026-12-19T21:51:00Z`, `expires_at=2026-12-26T21:51:00Z` (tope 7 días). `next_review_at` = próxima
   reunión oficial ya presente en el JSON y en `cb_meetings.csv`.
4. **BFS**: `fetch_chf_cpi.py` pide connect 30 s y lectura 90 s. `ingest` acepta `connect_timeout` opcional; el defecto
   sigue en 10 s para el resto de descargadores.

## Sin cambios

Fórmulas de voto, umbrales, señales, ACM, s01b, factor USD, reglas de frescura, `rule_version`. No se imputan los
huecos BoE/BoC/RBA/RBNZ. No se rellenan CSV a mano. `NZD_OCR` no se renovó (no formaba parte de este lote).

## Pruebas

- `tests/test_agent_fred_fallbacks.py`: parseo Treasury/NY Fed, esquema CSV, FRED 403 → respaldo publica, ambas fuentes
  caídas → fichero intacto.
- `tests/test_p10_chf_cpi.py`: connect/read timeout BFS.
- Lote 3 / 3B: FRED sigue equivalente cuando responde; F5 de US bills sigue exigiendo fallo parcial si Treasury también cae.
- Tests dirigidos de este lote en verde (57). La suite completa y `validate_smoke.sh` las corre GitHub Actions en el PR.
- Comprobación en vivo 2026-12-19: FRED seguía en 403; el respaldo Treasury publicó US bills al 2026-12-18
  (4.42 / 4.61 / 4.74 / 4.81); NY Fed SOFR 2026-12-17 = 4.17; BFS noviembre 2026 = 1.40. Esos CSV no se incluyen
  en este PR: la siguiente pasada de Actions los publica.

## Siguiente

Tras integrar, la siguiente pasada `daily`/`intraday` debe publicar US bills al 2026-12-18 vía Treasury mientras FRED
siga en 403, refrescar SOFR desde NY Fed, y dejar de marcar `LAST_FETCH_FAILED` en CPI si el DAM responde dentro de 30 s.
Renovar `NZD_OCR` cuando caduque su evidencia (2026-12-19T21:02:00Z) en una pasada aparte, con fuente RBNZ.
