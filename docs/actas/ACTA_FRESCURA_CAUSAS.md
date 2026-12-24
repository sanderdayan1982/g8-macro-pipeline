# ACTA · Causas de los avisos de frescura (24-dic-2026)

**Orden literal de Sander (24-dic-2026):** «ARREGLALO PERO INTENTA QUE CADA ARREGLO QUE HAGAS SEA PERMANENTE ,Y ASI DEJAR DESPUES INSTRUCIONES CLARAS PARA ENZO»
Punto de partida: 23 incidencias (12 a revisar, 11 con dato en fecha y último intento fallido), 24-dic 16:03 UTC.

| Aviso | Causa medida | Arreglo |
|---|---|---|
| 11 RETRY y varios ACM | API del BIS caída (503): 5 pasos × ~150 s; la pasada se quedó sin tiempo | El corte del lote 1 solo cubría la pasada diaria. Ahora también `intraday_fetch.yml` y `feed_recovery.yml` |
| €STR, EUR 3M, EUR 5Y | El BCE sirvió la copia del día anterior (200 OK) con el dato del 23 ya publicado | `g8common/ecb_fresh.py`: una segunda consulta que solo añade fechas nuevas; y otra oportunidad en la pasada US |
| DE 10Y (y spread ES−DE) | El Bundesbank no publica el 24 ni el 31-dic: ningún valor en 2015–2025 | Calendario `BBK_PAR_CLOSED` |
| CAD 2Y | La regla lo espera por la tarde y solo se recogía de noche | `fetch_cad_2y.py` en la pasada US, mismo lector y escritor que el motor |
| ACM USD | Letras del Tesoro (mismo día) frente a 5Y/10Y de FRED (día siguiente) | Al derivado se le exige lo exigible según calendario, no lo que una entrada adelanta |
| ACM AUD | Curva semanal de la RBA; se vigilaba como diaria | Su curva pasa a ser entrada declarada; margen 4 → 8 días hábiles, igual que `AUD_RY` (misma fuente) |
| GBP 6M y ACM GBP | El BoE no publica el punto 0.5Y desde el 7-dic | Nada que reparar: grupo `WAITING FOR SOURCE` |
| ES 10Y | El Banco de España sigue en el 21-dic | Espera real; sigue en `TO CHECK` |

## Página (v2.8.3)
Tres grupos: `TO CHECK`, `WAITING FOR SOURCE`, `RETRY`. Todos se cuentan y se listan. `WAITING` exige hueco declarado, o un solo día hábil que falta tras consultarlo a su hora. Dos días, descarga fallida o causa desconocida vuelven a `TO CHECK`. `enzo_triage.py` aplica la misma regla.

## Qué NO cambia
Motores, fórmulas, señales, modelos EST y valores publicados. Reglas de horario de `freshness_rules.csv`: sin tocar. Ningún test existente se ha cambiado.
Cambia un umbral de **vigilancia** (margen de `AUD_ACM`), no de señal.

## Tests
`tests/test_freshness_root_causes.py`. La prueba del corte del BIS recorre todos los workflows y encontró uno que faltaba (`feed_recovery.yml`).
