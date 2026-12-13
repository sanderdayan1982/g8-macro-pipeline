# t676u · GBP_BILL_6M y ACM_G8_GBP: hueco de fuente BoE = incidencia visible (SOURCE_GAP)

13-dic-2026 · orden de Sander t676u (OWNER) · sustituye el «CURRENT por hueco de la fuente» de t667u (#186).

## Orden t676u (literal)

[t676u]
RESPUESTA A ENZO · t676u · GBP SOURCE_GAP · 13-dic-2026

OK. Un dato al que le falta el punto de 0,5 años desde el 04-12 no puede salir como CURRENT. La regla del repo es que los fallos se vean.

1. En tests/test_t667u_boe_source_gap.py (líneas 74 y 114), cambia las dos aserciones a SOURCE_GAP. Añade el comentario «t676u (OWNER 13-dic-2026): hueco de fuente BoE = incidencia visible, no CURRENT».
2. health_monitor cuenta SOURCE_GAP como incidencia. Con eso health.json pasa a DEGRADED con 2: GBP_BILL_6M y ACM_G8_GBP.
3. No se tocan el FFILL del ACM, los valores, los votos ni ningún otro estado.
4. Vuelta automática: si el BoE vuelve a publicar el punto de 0,5 años, las dos series vuelven solas a CURRENT y la incidencia se cierra sin intervención. Añade un test para esto.
5. Aviso: un solo Telegram al abrir la incidencia y otro al cerrarla. Que no se repita cada día.
6. Suite completa y smoke en verde, acta, merge y una regeneración de health.json. En el informe pon el estado de las dos series y los contadores totales.

## Qué cambia

1. **Estado.** `scripts/health_derivatives.py` (`boe_short_end_gap`): GBP_BILL_6M pasa de `CURRENT / SOURCE_RANGE_GAP` a `SOURCE_GAP / SOURCE_RANGE_GAP`, y ACM_G8_GBP de `CURRENT / INPUT_SOURCE_GAP` a `SOURCE_GAP / INPUT_SOURCE_GAP`. Se conservan flags, `have_max` (2026-12-04), `gap_since`, `last_official_obs` y `evidence_source`. Ningún otro estado cambia.
2. **Incidencia.** `scripts/health_monitor.py` (`is_counted_issue`): SOURCE_GAP cuenta como incidencia. health.json queda `DEGRADED` con 2 issues (GBP_BILL_6M.csv y ACM_G8_GBP.csv), `source_gaps` sigue listándolas, y el panel (`docs/js/health.js`, sin cambios) muestra «2 INCIDENCIAS» y, en la tabla, estado SOURCE_GAP con la última observación 2026-12-04 y el motivo.
3. **No se tocan** el FFILL del ACM, los valores de las series, los votos, las señales, los umbrales ni ningún otro estado.
4. **Vuelta automática.** `boe_short_end_gap` solo actúa sobre ítems LATE. Cuando la BoE vuelve a publicar el 0.5Y y la ingesta (`fetch_gbp_bills`) lo recoge, el motor de frescura da CURRENT, la función no interviene, el ítem sale de `issues` y la incidencia se cierra sin intervención. Si la BoE publica un 0.5Y que todavía no hemos ingerido, el ítem sigue LATE (fallo nuestro, incidencia normal).
5. **Aviso, uno al abrir y otro al cerrar.** Mecanismo existente: `notify.AlertBook` (`scripts/g8common/notify.py`), invocado por `health_monitor.py --notify`, que el vigilante del VPS (`g8-ingest-watch`) ejecuta en cada pasada. El estado «ya avisado» vive en `data/_ingest/health_alert_state.json` (clave `active`, con el texto y `sent_ts`), que el vigilante publica tras cada pasada ([vps-push] ingest-watch). Cambios: función nueva `alert_texts(issues)` en `health_monitor.py`; el texto de SOURCE_GAP solo lleva el último dato y el inicio del hueco (nunca el «esperado», que avanza cada día y reabriría el aviso) y sus claves van en `no_remind`, así que AlertBook no manda recordatorio a las 24 h. Al abrirse sale un NEW; al desaparecer de issues, un RESOLVED. Las demás incidencias conservan su recordatorio diario.
6. **Despliegue.** No cambia nada de `infra/vps` (g8-macro-data): el vigilante del VPS clona main del pipeline en cada pasada y usa estos scripts. No hace falta `enzo_ops_deploy.py --admin`.

## Tests

- `tests/test_t667u_boe_source_gap.py`, líneas 74 y 114 (autorizado, t676u): las dos aserciones pasan a `("SOURCE_GAP", …)`, con el comentario «t676u (OWNER 13-dic-2026): hueco de fuente BoE = incidencia visible, no CURRENT». Ningún otro test existente modificado.
- Nuevo `tests/test_t676u_source_gap_incident.py` (fixture fijo `tests/fixtures/t667u_boe_gap/`, t634u):
  - las dos series cuentan como incidencia y conservan el dato del 4-dic;
  - vuelta automática a CURRENT de GBP_BILL_6M y ACM_G8_GBP cuando la BoE publica otra vez el 0.5Y; un 0.5Y publicado y no ingerido sigue LATE;
  - ciclo de aviso con AlertBook: 2 NEW el primer día, cero avisos durante 6 días (pasadas cada 12 h, con el «esperado» avanzando), 2 RESOLVED al cerrar y cero después; las demás incidencias siguen con su REMIND a las 25 h.
