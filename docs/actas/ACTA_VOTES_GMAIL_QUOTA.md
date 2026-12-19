# ACTA — Votes ingest: cupo Gmail por minuto y recuperación de placeholders

## Hallazgo
El 18-dic-2026 `Votes ingest` falló cinco veces (03:01, 04:21, 09:15, 10:40 y 20:13 UTC) con `Gmail failure (api) on attempt first/final. Session 2026-12-17.` El token OAuth era válido: en los intentos finales el log llegó a `gmail window pages=2 ids=112` y el fallo ocurrió después, al pedir cada mensaje.

Sesiones anteriores del mismo cliente sí cerraron: el 16-dic y el 17-dic el intento final listó `pages=1 ids=65` y terminó en ~25 s. El 18-dic la ventana de la sesión 2026-12-17 listó 112 ids y el proceso murió a los ~47–53 s, el tiempo de leer del orden de un centenar de mensajes y agotar reintentos.

Fuente primaria del cupo, consultada el 18-dic-2026: https://developers.google.com/workspace/gmail/api/reference/quota (página actualizada el 12-dic-2026). `messages.get` con `format=full` cuesta 60 unidades; `messages.list` cuesta 5; el tope es 6.000 unidades por minuto por usuario y proyecto. 65 lecturas full = 3.900 < 6.000. 112 lecturas full = 6.720 > 6.000. Hacia la lectura ~100 Gmail responde `403 User rate limit exceeded`. El cliente reintentaba como máximo 20 s, insuficiente para una ventana de un minuto, y el log no llevaba el HTTP ni el `reason`.

`data/votes.csv` de la sesión 2026-12-17 quedó con 120 filas: 105 `MISSING`, 8 `STALE` de RTF10 sin `id_correo` (el sustituto que escribe el fallo de Gmail) y 7 `FRESH` de E21. El fichero era append-only por `(fecha_cierre, script, ccy)`, así que repetir el workflow no sustituía esos placeholders.

El cierre t+1 de la sesión 2026-12-17 es el 18-dic-2026 17:00 America/New_York (22:00 UTC). Esta acta no cambia esa regla.

## Decisión
- El cliente Gmail cuenta las unidades de list y get full y espera a que la ventana de 60 s tenga hueco antes de cruzar 6.000. La pausa de 0,15 s entre gets no cambia.
- 429 y 403 `rateLimitExceeded` / `userRateLimitExceeded` se reintentan con backoff hasta 32 s por espera y 70 s en total, y respetan `Retry-After` si es un número. Siguen siendo fallo `api`, no `auth`.
- Un 5xx, un timeout o un corte de red se reintentan. El stderr y Telegram añaden `HTTP <status>` y el `reason`/`status` de la lista blanca, o `error=timeout` / `error=network`. No se registran cuerpo, `error.message`, cabeceras ni tokens.
- Un placeholder (`MISSING`, `INGEST_INCOMPLETE`, o `STALE` sin `id_correo` ni `hora_recepcion_utc`) se sustituye en su sitio cuando una pasada posterior trae la fila real. Una fila `FRESH` y cualquier fila que ya tenga `id_correo` no se reescriben. El merge de `votes.csv` aplica la misma regla para que un push concurrente no devuelva el `MISSING`.

## Sin cambios
Fórmulas, umbrales, `rule_version`, voto, ventanas, E21, corte 05:15 WAT, t+1, COLUMNS e `inputs_hash`. No se reescriben filas históricas `FRESH` ni el `votes.csv` publicado en este commit.

## Pruebas
`tests/test_votes_gmail_quota.py`, `tests/test_votes_missing_upgrade.py`, y los tests de Gmail/API/merge actualizados para el sufijo HTTP.

Python 3.11.10, 18-dic-2026:
- Tests de votos/Gmail/filtros (`test_votes_gmail_quota`, `test_votes_missing_upgrade`, `test_votes_gmail_window`, `test_votes_gmail_api_error`, `test_votes_ingest`, `test_votes_csv_push`, `test_t656u_filters_vote_dir`, `test_votes_csv_validator`): 82 ran, OK.
- Suite completa: 1825 ran, 15 skipped, 6 errors. Los 6 son `FileNotFoundError` de `data/OPTIONS_SURFACE.json` y `data/CME_OPTIONS_C1_shadow.json`, que no están en este checkout (mismo rojo ya anotado en ACTA_T399U / ACTA_T417U). Ningún test de votos falló.
- El resto de `validate_smoke.sh` (s01b, YAML, registry, JS, brief en seco, imports, render Chromium: 7 paneles, sin excepciones) pasó.

## Siguiente
Cuando este cambio esté en `main`, relanzar `Votes ingest` para la sesión 2026-12-17 (`attempt=final`) antes del cierre t+1 si aún no ha pasado; si ya pasó, hace falta OK del propietario para saltarse t+1. El log nuevo dirá el HTTP y el reason si Gmail vuelve a fallar.
