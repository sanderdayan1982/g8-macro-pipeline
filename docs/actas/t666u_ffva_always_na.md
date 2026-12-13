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

```
[ver ORDEN_ENZO_t666u_respuesta_t657u.md copiada abajo]
```
