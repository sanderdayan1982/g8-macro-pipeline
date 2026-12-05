# ACTA — consulta única a Databento: OI de la sesión 2026-12-03 (t488u + t489u, 5-dic-2026)

**Órdenes:** Sander, t488u (5-dic-2026 19:00 WAT, «Databento get_cost») y t489u (5-dic-2026 19:05 WAT, cambia el punto 2). PR para revisión de Claude. No se fusiona hasta orden de Sander. Un solo lanzamiento.

> «t489u · orden expresa de Sander 5-dic-2026: consulta única a Databento con tope < 5 USD.»

## Hallazgo
La sesión 2026-12-03 de `cme_options` falla la cordura de EUU (OI en cero) en los dos turnos del 4-dic. El OI llega a cero solo en EUU, JPU, GBU, 6E, 6J y 6S; ADU, CAU, CHU, 6B, 6A y 6C salen bien. El colector pide una ventana fija que acaba a las 06:00 UTC del día hábil siguiente (`cme_options_collector.py`, `process_session`), así que los reintentos fallan igual. Hipótesis sin verificar: el OI de esos seis productos llegó después de esa hora. Verificarla exige leer a Databento.

## Decisión
- Workflow nuevo `databento_oi_probe.yml`: **solo `workflow_dispatch`, sin `schedule`**. Usa el secreto de GitHub `DATABENTO_API_KEY`, que no sale de GitHub (no se copia al VPS).
- `scripts/tools/databento_oi_probe.py`, con la misma `DATASET`, `STAT_OI`, URL base y simbología `parent` que el colector (las importa; el colector no se toca):
  1. Un único `metadata.get_cost` (schema `statistics`; EUU.OPT, JPU.OPT, GBU.OPT, 6E.FUT, 6J.FUT, 6S.FUT; inicio 2026-12-03; fin 2026-12-05T12:00Z, recortado al fin disponible).
  2. **Si el coste es ≥ 5.00 USD (incluido exactamente 5.00): rc 0 y «coste ≥ 5 USD: no se consulta». Nada más.**
  3. Si es < 5.00 USD: un `timeseries.get_range` por producto, solo lectura, en memoria.
  4. Salida solo: por producto «OI 3-dic: cero / no cero» y la hora de llegada (`ts_recv`, UTC y WAT) con un sí/no a «después de las 06:00Z del colector». «Cero» = ninguna fila de OI de esa `ts_ref` con cantidad > 0 (spreads excluidos). Ninguna cifra de mercado, y el script corta la línea si aparece un dígito fuera de fechas, horas, nombres de producto y coste.
- El coste exacto de `get_cost` sí sale en el log y en el informe (no es dato con licencia).
- No escribe ficheros, no hace commits, no sube artefactos; `permissions: contents: read`; la clave solo está en el entorno del paso de la consulta, nunca se imprime ni se vuelca el entorno (ni `set -x`). Los errores solo muestran la clase de la excepción o el código HTTP.
- Esta excepción a «nunca pagar nada más» vale **solo para esta consulta**.

## Sin cambios
`cme_options_collector.py`, su umbral (`MIN_OPT_OI_ROWS`) y su comprobación de cordura, `cme_options.yml`, `daily_update.yml`, `test_cme_options_private_status.py` y cualquier test existente. No se lanza el colector ni este workflow.

## Pruebas
`tests/test_t488u_databento_get_cost.py` (nuevo, API falsa, sin red ni clave real): parada con coste ≥ 5 (5.00 exacto incluido) sin ninguna consulta; sigue con < 5; mismos dataset y símbolos que el colector; cero / no cero y hora de llegada; ninguna cifra de mercado en la salida; la clave no sale en ninguna ruta (incluidas las excepciones); solo lectura (sin ficheros, sin git, sin artefactos); workflow solo `workflow_dispatch` y sin `schedule`.

## Siguiente
Revisión de Claude y orden de merge de Sander. Después, un solo lanzamiento; el resultado decide ventana más larga, pasada tardía o sesión incompleta (metodología: solo con OK de Sander). Mientras el 3-dic siga bloqueando, `cme_options` seguirá fallando.
