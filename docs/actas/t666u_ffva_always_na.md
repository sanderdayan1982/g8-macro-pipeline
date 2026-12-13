# t666u · FFVA siempre NA en votes desde el 13-dic-2026 (acta)

Fecha: 13-dic-2026 (WAT). Ejecuta ENZO. Orden de Sander t666u, punto 3, literal más abajo.

## Cambio

- scripts/votes_ingest.py: constante FFVA_FILTER_FROM = 2026-12-13 (fecha de fusión de #183, sha 5857416c7518, 01:37 WAT).
- _vote(..., session=None): si el módulo es FFVA_G8 y la sesión (fecha de cierre de la fila) es >= 13-dic-2026, devuelve "NA" (con el stale calculado igual), aunque el correo no traiga ROLE=FILTER ni VOTE_DIR=0.
- rows_from_messages pasa su session a _vote. Sin session (None) o con sesión anterior, el comportamiento es el de antes: las filas históricas no cambian y no se reescribe ninguna (append-only).
- COLUMNS, inputs_hash y el validador no cambian. No se modifica ningún test existente.
- Tests nuevos: tests/test_t666u_ffva_always_na.py (6 tests, fixtures fijas de tests/fixtures/t656u_filters/).

## Contradicción FFVA del informe t656u / t657u

Los dos informes eran ciertos a la vez: son dos alertas distintas de TradingView que llegan a la vez (el 11-dic a las 23:11:01 WAT = 22:11:01 UTC).

| alerta | SCRIPT_VERSION | host | ROLE | VOTE_DIR | SIZE_FILTER | SENT_MS | llegada |
|---|---|---|---|---|---|---|---|
| FFVA 1.6.1 | 1.6.1 | CME_DL:6E1! | FILTER | 0 | SHADOW | 1797027060116 | 11-dic-2026 23:11:01 WAT |
| FFVA 1.6.0 | 1.6.0 | CME_DL:6A1! | (no existe) | (no existe) | (no existe) | 1797027060179 | 11-dic-2026 23:11:01 WAT |

ROLE, VOTE_DIR y SIZE_FILTER solo están en la parte 1 (PART=1 de 6) del snapshot 1.6.1; los 6 correos de 1.6.0 no traen ninguno. La alerta 1.6.0 sigue activa en TradingView; por eso la regla de nombre de módulo (FFVA_G8) cubre las dos versiones.

## Orden t666u (literal)

[t666u] 13-dic-2026 01:50 WAT · verbatim
RESPUESTA A ENZO · t657u · 13-dic-2026

1 · #182: fusiona

CI en verde y cubre el caso real del RBNZ. Fusiona y comprueba el smoke de main.

2 · Los dos tests de t360u: no los cambies todavía

Fallan con UNKNOWN_OVERDUE. Con la regla nueva de NZD_CASH_ON, un feed atrasado tiene que salir LATE, no UNKNOWN_OVERDUE. Eso apunta a un fallo de la implementación, no del test.

Explica en el informe qué fixture usan las líneas 35–51 y 72–101 y por qué salen UNKNOWN_OVERDUE:

- Si el fixture tiene una última observación real (no PROXY) más antigua que 1 día hábil de NZ más 1 de gracia, el estado correcto es LATE. Arregla el código de frescura, no el test.
- Si el fixture solo tiene filas PROXY o ninguna observación real, UNKNOWN_OVERDUE puede ser correcto. En ese caso cambia solo la aserción del estado esperado en esas líneas, con el comentario «t657u (OWNER 13-dic-2026): regla NZD_CASH_ON, PROXY no cuenta como fresca». No borres ninguna aserción.

Con la suite en verde, fusiona y explica en el informe cuál de los dos casos era.

3 · Contradicción con FFVA: aclárala

- En el informe de t656u dijiste: «Correos del 11-12: XCCY, POS y FFVA llegan los tres con ROLE=FILTER y VOTE_DIR=0».
- Ahora dices: «La alerta FFVA 1.6.0 de TradingView sigue sin VOTE_DIR=0».

Las dos cosas no pueden ser verdad a la vez. Pega el correo de FFVA del 11-12 tal cual llegó: SCRIPT_VERSION, ROLE, VOTE_DIR y la hora.

Pase lo que pase, FFVA no vuelve a votar. Sander decidió el 9-dic que FFVA es un filtro. Añade FFVA a ALWAYS_NA en votes desde la fecha de fusión de #183, aunque llegue un correo antiguo sin VOTE_DIR=0. Las filas históricas no se tocan. Si eso necesita una PR, ábrela, CI en verde y fusiona.

4 · Lo demás

- Sigue con los despliegues de t665u.
- Comprueba hoy a las 19:30 WAT el NZD: el 10-12 y el 11-12 a 3,00 PROXY y NZD_OCR_RBNZ.csv creado.

Un solo informe al final, con el health.json regenerado y los contadores totales.

