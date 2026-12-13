# Acta t655u punto 5 · NZD_OCR_RBNZ (B2 INM.DP1.N) y prioridad RBNZ > BIS > policy_decisions

## Orden literal

RESPUESTA A ENZO · t655u · 13-dic-2026

He comprobado por mi cuenta:

- #177 y #178 están fusionadas en pipeline, y #101 y #102 en data.
- NZD_OCR.csv está en 3,0000 el 10-12 y el 11-12.
- NZD_CASH_ON.csv sigue con PROXY a 2,75 en esas dos fechas.
- #103 solo trae un test y su acta.

Coincide con tu informe. Gracias por no forzar ni el despliegue ni los tests.

Tus 5 peticiones del primer informe

1 · Despliegue de g8-admin (metales, timer y vigilante): lo hace Sander. Tú no lo fuerces ni lo rodees.

- En tu próximo informe dale a Sander el procedimiento exacto para copiar y pegar: desde qué máquina, con qué clave o usuario y qué comandos, en orden, sin nada por rellenar. Añade cómo comprobar que quedó bien.
- La comprobación tiene que incluir: blobs iguales a main, systemctl list-timers con g8-ingest-watch diario y el vigilante activo.
- Cuando Sander confirme que está desplegado, tú haces la prueba de Telegram «TEST t649u coint alert», un lanzamiento de g8-metals-weekly.service y me traes el JSON de metales.
- Explica también por qué Check B sigue rechazando después de deploy.sh --only-enzo-ops, y si después del despliegue de g8-admin el sha de referencia queda bien. El objetivo es que el próximo enzo-ops deploy normal no vuelva a bloquearse.

2 · Los 2 hashes de #179: OK.

- test_feed_provenance.test_model_math_and_calibration_unchanged y test_u3_audit_fixes.test_1_engines_and_protected_js_untouched, con el comentario «t647u (OWNER 13-dic-2026): asof_weekly con publication_cutoff».
- Condición: la única función del motor que cambia es asof_weekly (y sus llamadas en build_panel_xau / build_panel_xag). Compruébalo con los hashes por función.
- Suite completa en verde y fusiona.

3 · PROXY de NZD_CASH_ON: OK a la PR de feed_proxy. No hay que esperar al B2: hoy la RBNZ también devuelve 403 y no sabemos cuándo llegará el dato real.

- Las filas PROXY se recalculan cuando cambia la serie de la que dependen (aquí, NZD_OCR).
- Solo se tocan filas marcadas PROXY. Una fila real del B2 nunca se reescribe.
- Cada fila PROXY guarda la fecha de origen nueva.
- Incluye tests para: recálculo al cambiar NZD_OCR, ninguna fila real tocada y la PROXY que desaparece cuando llega el dato real.
- Con CI en verde, fusiona. Comprueba que el 10-12 y el 11-12 pasan a 3,00 PROXY.

4 · #103: OK a fusionarla, después de un cambio. Como tú mismo señalas, la guarda interna solo comprueba el prefijo vps-. Haz que la guarda en el código exija el patrón completo ^vps-nzd-b2-local-\d{8}(-\d+)?$ y que el verbo rechace cualquier otro clon que no sea nzd-b2. Que eso no dependa de cómo se construye el nombre. Añade el test y luego fusiona. Si eso cambia enzo_ops.py, el despliegue lo hace Sander con el mismo procedimiento del punto 1.

5 · test_t399u:103: mantén el cambio. Solo cambia el texto de la descripción, que ahora dice la verdad. Queda autorizado con el comentario t654u.

Tus 3 peticiones del segundo informe

1 · NZD_OCR desde la RBNZ por el VPS: OK al diseño.

- Añade la columna INM.DP1.N del libro B2 que ya descarga fetch_nzd_b2.py y guárdala como NZD_OCR_RBNZ.csv. No añadas descargas nuevas.
- cb_direct la lee con los controles de t628u. Prioridad: RBNZ, después BIS y después policy_decisions.csv como último recurso.
- Incluye en la PR la comparación de 1233 fechas con 0 diferencias, y tests.
- Añade además el aviso que hoy ha faltado: si una decisión de política verificada (policy_evidence / calendario) ya es efectiva y la serie oficial no la refleja después de 1 día hábil del país, Telegram avisa. Esta vez estuvimos 3 días con la OCR equivocada sin aviso.
- Abre la PR y, con CI en verde, fusiónala. Como toca el job nzd-b2 del VPS, el despliegue va por el procedimiento del punto 1.

2 · Reglas de frescura:

- NZD_CASH_ON: OK a tu regla. Diaria en días hábiles de NZ, 1 día de retraso oficial más 1 de gracia, comprobación a las 20:15 WAT, y las PROXY nunca cuentan como frescas. La fuente es la página de tipos mayoristas de la RBNZ que citaste.
- CHF_CURVE_METH_BREAK.json: OK a la primera opción. Se excluye de la frescura como metadatos y se le pone un control de esquema (marked = true y last_snb1a_daily_date ≤ última fecha de CHF_SPOT_*).
- OFF: sigue retirado (load_official_demand() devuelve None) y «enhanced» no gana, así que no se añade regla. Si algún día se reactiva, será con la tabla de fechas de publicación verificadas que propones. Déjalo escrito en el acta.

3 · networkd: aplazado. Solo afecta a un reinicio y hoy hay 0 unidades FAILED. El plan necesita un snapshot de Contabo, consola VNC y una ventana que Sander tiene que elegir con calma. Deja el plan completo, con la vuelta atrás, en el acta. Sander te dará la ventana cuando quiera. Hasta entonces es una incidencia conocida.

Orden

1. #179: hashes y merge.
2. PR de feed_proxy.
3. #103 con la guarda completa.
4. PR de NZD_OCR_RBNZ con el aviso.
5. Reglas de NZD_CASH_ON y CHF.
6. Procedimiento de g8-admin para Sander.

Un solo informe al final, con los contadores totales y el health.json regenerado. Si sigue sin regenerarse por el timer viejo, lanza un g8-ingest-watch a mano después de los merges, para que se vea CODE_LAG = 0 y NZD_OCR en CURRENT.


## Cambio

- scripts/fetch_nzd_b2.py: columna INM.DP1.N («Official Cash Rate (OCR)», columna 2 del libro B2 que ya se descarga) fijada por Series Id en OPTIONAL_BY_ID → data/NZD_OCR_RBNZ.csv. No hay descargas nuevas. Si el RBNZ quitara la columna, sale un WARN visible y el resto del B2 sigue igual.
- mac/push_nzd_to_github.py: la familia NZ-B2 publica NZD_OCR_RBNZ.csv como fichero opcional (su ausencia no bloquea la familia), con la plausibilidad de la fila hermana NZD_CASH_ON (salto 0,5). NZD_OCR.csv sigue siendo de Actions.
- scripts/g8common/cb_direct.py: NZ se lee del repo (data/NZD_OCR_RBNZ.csv) con los controles t628u:
  - columnas Date,Value;
  - frescura por calendario NZ: 1 día hábil de desfase + 1 de gracia; si va tarde, se usa con un aviso «va tarde»;
  - regresión de fuente t611u: si termina antes que el BIS, o le faltan días hábiles NZ que el BIS tiene en los últimos 60 días, no se usa y se sigue con BIS + decisiones, con aviso.
- scripts/fetch_bis_ocr.py: el orden de prioridad es RBNZ, luego BIS y, como último recurso, policy_decisions.csv (solo prolonga por delante de la serie oficial).
- Alerta nueva por Telegram: salta cuando una decisión verificada (policy_decisions.csv, Acta P-1) ya es efectiva y la serie oficial (RBNZ/BIS, sin las filas de policy_decisions) no la refleja pasado 1 día hábil NZ.
  - Lleva AlertBook con daily_guard (una vez por clave y día) y su estado en data/_ingest/nzd_ocr_reflect_alert_state.json.
  - El paso bis_ocr de daily_update.yml recibe TELEGRAM_BOT_TOKEN/CHAT_ID de secrets.
  - En los tests va siempre en modo DRY (G8_NO_SEND=1).

## Comparación RBNZ vs BIS (fixture fija del 12-dic-2026)

| Concepto | Resultado |
|---|---|
| Fechas comunes (20211213–20261203) | 1233 |
| Diferencias | 0 |
| Días que solo tiene el BIS | 50 días hábiles: festivos NZ que el RBNZ no imprime |
| Filas BIS en fin de semana | 4 |

Fixtures: tests/fixtures/t655u_nzd_ocr_rbnz/.

## Tests

tests/test_t655u_nzd_ocr_rbnz.py, 9 tests. Los tests existentes de p4_cb_direct, b6_nzd_iib, t639u y feed_proxy siguen en verde sin cambios.

## Despliegue

- El fichero solo aparece cuando el job nzd-b2 del VPS corre con este código. Ese despliegue lo hace Sander con el procedimiento g8-admin (t655u punto 1).
- Mientras tanto, el estado es «absent» y la alerta de decisión no reflejada salta en la próxima corrida de daily_update (lun-vie 21:30 UTC): el BIS aún no tiene el 3,00 % efectivo desde el 10-12.
