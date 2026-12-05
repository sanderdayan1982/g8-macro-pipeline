# ACTA t485u · backfill de UNA fila (RY_G8_EUR 20261201 · RY_G8_JPY 20260928)

Orden de Sander, 5-dic-2026 (t485u pto 1).

## Hallazgo
`data/RY_G8_EUR.csv` no tiene la fila 20261201 (sí 20261130 y 20261202) y `data/RY_G8_JPY.csv` no tiene la 20260928
(sí 20260925 y 20260929). Los workflows `backfill-eur-real.yml` y `backfill-jpy-real.yml` reescriben el histórico
entero: no sirven para insertar una sola fila y no se usan.

## Decisión
Script de un solo uso `scripts/tools/backfill_one_row.py` (`--feed EUR|JPY --date YYYYMMDD [--dry-run]`) y un
workflow nuevo solo de dispatch `.github/workflows/backfill_one_row.yml`.

- Fuente oficial de esa fecha: libro mensual vigente del Bundesbank (hoja DD.MM.YYYY) / `ES{YYMMDD}.csv` del JSDA.
- Cálculo y escritor del diario, IMPORTADOS (no copiados): `fetch_eur_real.py` (`discover_xlsx_url`, `http_bytes`,
  `_sheets_by_date`, `compute_sheet`, `_result_row`, `render_upsert`) y `fetch_jpy_real.py` (`_fetch_day`,
  `parse_csv`, `compute`, `render_csv_multi`).
- Si la fecha ya está: NOOP (rc 0), sin descargar.
- Guarda antes de escribir: el cambio es exactamente 1 línea «+» y 0 «-», la nueva es la de esa fecha, entre sus
  vecinas por fecha, y el resto del fichero queda byte a byte igual; si no, rc 3 y no se escribe.
- Escritura atómica. rc: 0 OK/NOOP · 1 fuente/cálculo · 2 uso · 3 guarda.
- El workflow lleva `dry_run=true` por defecto; con `false` commitea solo ese CSV tras comprobar otra vez 1+/0-:
  `data: backfill RY_G8_<FEED> <fecha> [skip netlify]`. Sin schedule.
- El libro del Bundesbank se descubre como en el diario (mes vigente): para una fecha de otro mes el script se
  niega (rc 1); no hace falta para estas dos fechas.

## Sin cambios
Ningún test existente, ningún workflow existente (ni `daily_update.yml`), ni `fetch_*.py`, ni `backfill_*.py`, ni
metodología, ni Pine, ni la suite G8 congelada. No se ha lanzado ningún backfill.

## Pruebas
`tests/test_t485u_backfill_one_row.py` (nuevo): inserta una fila en su sitio; ya existe = NOOP sin descarga; nunca
toca otras filas; aborta si el diff no es 1+/0-; --dry-run no escribe; fallos de fuente; informe sin cifras; funciones
importadas; forma del workflow. Datos sintéticos, sin red.
Dry-run real contra las fuentes oficiales (5-dic-2026): EUR 20261201 y JPY 20260928, fila oficial encontrada, diff +1/-0.

## Siguiente
Tras el merge, lo ordena Sander: un solo lanzamiento por feed (workflow «Backfill one row», `dry_run=false`),
en fin de semana o festivo y sin turno de ese feed ese día.
