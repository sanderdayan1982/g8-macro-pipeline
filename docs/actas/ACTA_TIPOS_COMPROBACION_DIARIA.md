# ACTA · Comprobación diaria de los tipos oficiales (25-dic-2026)

**Orden literal de Sander (25-dic-2026):** «ESTO. SI PROCEDE: El sistema mira cada día la web oficial de cada banco y compara el tipo con el nuestro. Si coincide, la nota se renueva sola, con la prueba guardada. Si no coincide o la web no responde, no renueva nada y te avisa».

## Por qué
La nota de cada banco caducaba a los 7 días y había que renovarla a mano. Del 11-nov al 24-dic, las notas caducadas fueron la causa individual más frecuente de aviso (17 % del tiempo total en aviso).

## Qué se lee

| Banco | Fuente oficial | Comprueba |
|---|---|---|
| BoE | página de Bank Rate | tipo y próxima reunión |
| BoJ | portada en inglés | Complementary Deposit Facility y próxima reunión |
| SNB | RSS de tipos | SNB policy rate con su fecha |
| RBA | página Cash Rate Target | fila vigente de la tabla |
| RBNZ | libro B2 (lo descarga el VPS) | OCR con su fecha. La página responde 403 a programas y ese bloqueo se respeta |

Tienen que coincidir tres cosas: la web oficial, la nota y la serie publicada.

## Límites
- Solo se renueva la **vigencia**: máximo 7 días y nunca más allá de la próxima reunión.
- El tipo, la fecha efectiva y `sources/policy_evidence.json` siguen siendo del dueño. El programa no los toca. Si la nota cambia, la renovación automática anterior deja de contar.
- Un desacuerdo anula también la renovación anterior y sale como ERROR (`POLICY_MISMATCH`).
- En día de decisión no se renueva antes de las 21:00 UTC.
- Aviso por el camino de siempre: `ingest_watch` → Telegram.

## Prueba
Ejecutado en la máquina de GitHub el 24-dic-2026 (UTC), run 51685424179: los cinco `MATCH`. Es el primer registro de `data/_ingest/policy_check_log.jsonl`. Tests: `tests/test_policy_daily_check.py` (13). Ningún test existente se ha cambiado.

> **Ampliada el mismo día por `ACTA_TIPOS_ENTRAN_SOLOS.md`:** los cambios de tipo también entran solos.
