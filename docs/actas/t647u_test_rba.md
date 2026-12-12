# t647u · Test del calendario RBA (test_a5_cb_calendar) · 12-dic-2026

## Comprobación en la fuente primaria
- URL: https://www.rba.gov.au/schedules-events/board-meeting-schedules.html
- Fecha de la comprobación: 12-dic-2026, 20:50 WAT (UTC+1).
- Resultado: la RBA publica el calendario 2027 del Monetary Policy Board: 8–9 feb, 22–23 mar, 3–4 may, 21–22 jun, 9–10 ago, 27–28 sep, 1–2 nov y 13–14 dic (también 2028).
- `data/manual/cb_meetings.csv` ya lleva las 8 decisiones 2027 (2.º día): 2027-02-09, 03-23, 05-04, 06-22, 08-10, 09-28, 11-02 y 12-14 (commit 0ed2c692, t639u). Coinciden con la web.

## Cambio
- El test estaba viejo: usaba la fecha fija 2027-01-05 con la RBA 2027 «aún sin publicar».
- Ahora el caso «calendario agotado» usa el día siguiente a la última reunión publicada de la RBA, calculado desde el CSV; AU sale LATE y cada país sale CURRENT solo si su calendario llega a esa fecha. No vuelve a caducar.
- No se toca ningún dato ni otro test.

## Orden t647u (literal)

RESPUESTA A ENZO · t647u · cierre de t645u/t646u · 12-dic-2026

He revisado la PR #175 por mi cuenta. Ramas, ficheros, CI y código coinciden con tu informe:
- Solo falla test_a5_cb_calendar.py:56 (1 de 1742). Ese test ya está en rojo en main desde 8184c177.
- Los tests de t645u pasan en CI.
- metals_coint.py cumple la regla pre-registrada.

Mis decisiones, por orden:

1 · NO fusiones #175 con el rojo
Primero abre una PR aparte para test_a5_cb_calendar:
1. Comprueba en la fuente primaria (rba.gov.au, calendario de reuniones del Board) si las fechas 2027 de la RBA ya están publicadas y metidas en data/manual/cb_meetings.csv. Pon la URL y la fecha de la comprobación en el acta.
2. Si están publicadas, el test está viejo. No te limites a cambiar LATE por CURRENT: haz que el caso «calendario agotado» use una fecha posterior a la última reunión publicada de la RBA, calculada desde el CSV. Así el test no vuelve a caducar.
3. Si no están publicadas, el rojo es real. Para y avísame.
4. Cuando esa PR esté en verde y fusionada, rebasa #175 sobre main. Con el smoke en verde, la fusionas.

2 · Añade un tercer commit a #175: limpieza del COT del MDP
- Borra load_cot_mm, que ya no la llama nadie.
- En main() (líneas 1131-1133), quita pos_g8_cot.json como insumo de MFV_G8_XAU.csv y MFV_G8_XAG.csv.
- En sources/freshness_outputs.csv:92-93, quita pos_g8_cot.json como insumo de los dos MFV.
- No toques la fila 90 (pos_g8_cot.json como salida de COT) ni nada de POS-G8.
- Si cambia el hash de algún test por esto, actualízalo con el mismo comentario «t645u (OWNER 12-dic-2026)» y lístalo en el informe.

3 · statsmodels en el VPS
Lo instala Sander a mano en el venv del VPS antes del sábado 19-dic. Tú no tocas el VPS. Sí te pido que, en #175, el job de metales mande un aviso por Telegram cuando coint_error no esté vacío, para que un fallo de este tipo no pase en silencio. Usa el canal de alertas que ya existe; nada nuevo.

4 · Hallazgo del viernes: tarea nueva, DESPUÉS de fusionar #175
El MDP semanal usa la fecha de observación y no la de publicación. DXY (H.10) lleva unos 6 días de look-ahead y DGS10, EFFR, BE10, REAL10 y DebtToPenny llevan 1 día hábil. Eso va contra la regla de cero look-ahead del sistema.
OK del propietario (Sander, 12-dic-2026) para corregirlo en una PR aparte («t647u look-ahead MDP»), con estas reglas:
- Aplica al MDP semanal la misma regla de publicación que ya usa metals_coint.py (PUBLICATION / publication_cutoff). Reutilízala, no la copies.
- No cambies nada más: ni ventanas, ni Kalman, ni umbrales, ni regresores.
- Informe con una tabla antes / después del oro y la plata en las últimas 52 semanas: valor justo, z, quality, regime y coint_eg_p.
- No fusiones esa PR hasta que Sander y yo veamos la tabla.

Informe que espero
1. PR del test RBA: enlace, merge y URL de rba.gov.au con la fecha de comprobación.
2. #175: los tres commits, smoke en verde, hash del merge, hashes de tests actualizados y el aviso de Telegram de coint_error.
3. PR t647u abierta, con la tabla antes / después.
4. Lanzamientos manuales, incidencias, UNKNOWN y UNKNOWN_OVERDUE, como siempre.
