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

## Instalación en el VPS (ENZO, orden t764u de Sander, 24-dic-2026)

- Hora de instalación: **24-dic-2026 22:00:12 UTC = 23:00:12 WAT**, antes del plazo (mié 30-dic 21:05 UTC).
- Vía: `enzo_ops_deploy.py --admin c9f5ba00` (merge del PR #127 de g8-macro-data). El «deploy» normal se rechazó por Check B (cambia `systemd/g8-port-run.timer`, va con g8-admin). Dry-run previo: solo diferían `bin/g8_port_run_vps.py` y `systemd/g8-port-run.timer`; protegido 0. Resultado: ok, 81/81 iguales a main, `g8-port-run.timer` reiniciado.
- Copia previa del timer y del script anteriores en `/srv/g8/archive/cot2x-20261224/`.
- `g8_port_run_vps.py` instalado: sha256 `22f829504a4682d6aaf715f25eb1ed3b82710ede5198e4e27b4fc976d8c3812b`, igual a `origin/main` de g8-macro-data; `py_compile` OK.
- `g8-port-run.timer` instalado: sha256 `95c0721b24984838384a00a743227829e4a0460390e5390f44b08a3bd190977c`, igual a `origin/main`; `daemon-reload` hecho; `enabled` y `active (waiting)`.
- Seis turnos: lun 21:05 UTC (22:05 WAT), mar 09:05 UTC (10:05 WAT), mié 21:05 UTC (22:05 WAT), jue 09:05 UTC (10:05 WAT), vie 21:05 UTC (22:05 WAT), sáb 09:05 UTC (10:05 WAT). Siguiente disparo: vie 25-dic-2026 21:05 UTC (22:05 WAT).
- El reinicio disparó una ejecución de recuperación (`Persistent=true`) a las 22:00:11 UTC, por el turno nuevo del mié 23-dic que aún no existía. Terminó bien a las 22:01:36 UTC: `COT_RESULT wrote=0`, todos los pasos rc=0.
