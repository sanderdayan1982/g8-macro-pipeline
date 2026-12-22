# Acta — US bills: FRED HTTP 200 con cola atrasada frente a Treasury (22-dic-2026)

Sin cambios de metodología, umbrales, `rule_version` ni fórmulas. No se modifica ningún fichero bajo `data/`.

## Hallazgo

Consulta de fuentes primarias: **2026-12-22**.

1. `data/US_BILL_3M.csv`, `US_BILL_6M.csv`, `US_BILL_1Y.csv` y `US_BILL_2Y.csv` terminan en **2026-12-18**
   (4.4200 / 4.6100 / 4.7400 / 4.8100). `data/ACM_G8_USD.csv` termina en **2026-12-18**.
   `data/_ingest/health.json` (2026-12-22T17:13:30Z) marca esas series con `have_max` **2026-12-18**.
2. FRED `fredgraph.csv` el 22-dic-2026 responde HTTP 200 y la última observación de DGS3MO/DGS6MO/DGS1/DGS2
   sigue en **2026-12-18**:
   - https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS3MO&cosd=2026-12-15&coed=2026-12-22 → 2026-12-18 = 4.42
   - https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS6MO&cosd=2026-12-15&coed=2026-12-22 → 2026-12-18 = 4.61
   - https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS1&cosd=2026-12-15&coed=2026-12-22 → 2026-12-18 = 4.74
   - https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS2&cosd=2026-12-15&coed=2026-12-22 → 2026-12-18 = 4.81
3. La curva par diaria oficial del Tesoro ya publica **2026-12-21**:
   https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/2026/all?type=daily_treasury_yield_curve&field_tdr_date_value=2026&page&_format=csv
   → 12/21/2026: 3 Mo **4.45**, 6 Mo **4.65**, 1 Yr **4.76**, 2 Yr **4.86**. El 12/18/2026 coincide con FRED
   (4.42 / 4.61 / 4.74 / 4.81). No hay filas 12/19 ni 12/20 (fin de semana).
4. Causa en código: `scripts/fetch_us_bills.py` solo llama a `home.treasury.gov` cuando FRED lanza error o
   devuelve vacío. Un HTTP 200 de FRED con cola vieja se publica tal cual y no se anexan las fechas oficiales
   más nuevas. El respaldo de caída total (acta RELIABILITY 2026-12-19) no cubre este retraso.

## Decisión

- FRED sigue siendo el histórico primario.
- Si FRED devuelve filas, se consulta la curva Treasury del año de `fred_max` hasta hoy y se anexan solo
  fechas estrictamente posteriores (`date > fred_max`) con valor finito, en rango y con salto plausible
  (mismos cortes que `sources/plausibility_inherit.csv`). No se pisa ningún valor FRED. No hay `_FFILL`
  ni sesiones inventadas.
- Si el suplemento Treasury falla o agota el tiempo, se publica FRED y se registra un aviso; el paso no se rompe.
- Esquema CSV, formato `YYYYMMDD`, redondeo a 4 decimales, orden y deduplicado: sin cambio (`render_csv`).

## Sin cambios

Fórmulas de voto, umbrales, ACM, s01b, factor USD, `acm_g8.py`, dashboard. Los CSV de `data/` los regenera
`daily_update.yml` tras el merge.

## Pruebas

- `python3 -m unittest tests.test_agent_us_bills_fred_lag tests.test_agent_fred_fallbacks`
- `python3 -m unittest tests.test_lote3b_fetchers.Test_fetch_us_bills` (E1/E3/F5 tras instalar `requests`)
- No se relanza la suite de ~15 min en este entorno; GitHub Actions corre `validate_smoke.sh` en el PR.

## Siguiente

Tras integrar, la siguiente pasada `daily`/`intraday` debe publicar US bills al **2026-12-21** con los valores
oficiales Treasury mientras FRED siga en 2026-12-18, y `ACM_G8_USD.csv` podrá avanzar con esas entradas.
