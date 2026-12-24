# ACTA · COT dos veces por semana (COT-2X, 24-dic-2026)

**Orden literal de Sander (24-dic-2026):** «SI, ARREGLALO Y PON AL DIA EL COT».

## Qué cambió fuera
Desde el 16-dic-2026 la CFTC publica dos informes por semana, a las 15:30 ET: el miércoles con posiciones del lunes y el viernes con posiciones del miércoles.
Fuentes: https://www.cftc.gov/PressRoom/PressReleases/9336-26 y https://www.cftc.gov/MarketReports/CommitmentsofTraders/ReleaseSchedule/index.htm

## Qué fallaba
1. Las ventanas contaban **informes** (156 = 3 años solo con uno por semana). Con dos por semana, la ventana se iba acortando hacia año y medio.
2. No había pasada el miércoles: el informe del lunes no entraba hasta el viernes.
3. El control de frescura esperaba solo el informe del viernes con datos del martes.

## Qué se hizo
- `pos_g8_cot_collector.py` v1.2.0: ventanas en **días de calendario** (780 barras de lunes a viernes; plata 520), con el último informe vigente cada día, igual que POS-G8 en TradingView. `d_4w` y `d_13w` = 28 y 91 días. Desviación típica poblacional, como `ta.stdev`.
- Umbrales, códigos, fuentes y claves publicadas: **sin cambio**. Se añade `window_basis`.
- Turnos nuevos: miércoles 21:05 y jueves 09:05 UTC.
- Frescura: `weekly:WED+FRI`, datos de dos días antes. Las fechas oficiales que se salen de la regla están en `sources/release_exceptions.csv`.
- `sources/cftc_cadence.json` activado: su condición (dos fechas en una misma semana) se cumplió con el 14 y el 16-dic.

## Comprobación (informe del 21-dic, z de fondos apalancados)
| Divisa | Pipeline nuevo | POS-G8 v1.3.0 |
|---|---|---|
| EUR | −2.40 | −2.39 |
| GBP | −2.08 | −2.07 |
| JPY | +0.66 | +0.66 |
| AUD | +0.46 | +0.46 |
| CAD | +0.23 | +0.22 |
| CHF | −0.99 | −0.98 |
| USD | +0.76 | +0.75 |

GBP pasa de STRETCH− a **CROWD SHORT**: es el informe nuevo, no un cambio de umbral.

## Tests cambiados con esta orden
`test_t403u` (huella del timer), `test_t331u_b4` (cadencia activada), `test_relojes01_a2` y `test_suite_contract` (turnos), `test_t334u` (devuelve la fila COT a como estaba y exige la huella de siempre), foto `familias01_b` (z cambia 0,01–0,03 por la ventana). Nuevo: `tests/test_cot_2x.py`.

## Queda fuera
- `time_in_state` sigue contando **informes**, no semanas.
- El timer del VPS lo instala ENZO (ver la guía, apartado 12).
