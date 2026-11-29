# ACTA T417U — metals-shadow/weekly: brief con floor NA, .gitkeep de la cadena y verify privado

**Decisión:** Sander, 29-nov-2026, orden t417u punto 2 (opción A). Cambios preparados con Codex para un PR contra `main`. Claude revisa antes de fusionar. Instalación prevista para el lunes 30-nov antes de las 23:45 WAT (turno metals-shadow, 22:45 UTC).

## Hallazgo

Metals-shadow del 27-nov y metals-weekly del 28-nov a las 07:00 UTC terminaron con `rc=1`. El cálculo y el ledger terminaron con `rc=0`.

1. `refresh_brief_snapshot` terminó con `rc=1`. Se reprodujo en local con el HEAD público el `TypeError: must be real number, not NoneType` de `build_brief`. El floor NZD está en NA/PROXY con `last=None` desde t331u. Tanto `summary_baseline` como `build_brief` aplicaban `%+.1f` a ese valor. El `generated_utc` del brief público seguía en el 25-nov a las 04:37 UTC. Los otros escritores del brief, usd-factor en el VPS y `daily_update`, usan el mismo `build_brief`. En `check_floors`, el formato recibe un `last` calculado.
2. `data/options/canonical/.gitkeep` está versionado desde el 3-jul (`ff666ab4`). Desde t399u, `scrub_licensed` borra el directorio con `rmtree`. El borrado del marcador queda registrado como `D` y `commit_and_push` aborta el push público.
3. `private_data.py verify` terminó con `rc=1`. En los blobs del turno del 28-nov, las dos copias de `brief.json` coincidían (`2ad656e9`). El `state.json` público estaba proyectado sin `SHARED_KEYS` y el privado las conservaba (`357a3272` en g8-macro-data). La ejecución local de `cmd_verify` con esos ficheros dio `compared=2 same=1 differ=1`, con `data/alerts/state.json` como única diferencia. Esto corrige el informe del 28-nov. El pull trae las filas 11 y 12 al path público. Tras la proyección de `apply_public_alerts` (t385u/t399u), el verify comparaba ese path contra el clon privado.

Si falla el refresh, puede faltar la copia privada de `brief.json`. Un workspace que solo recoja las copias privadas dejaría fuera ese fichero y haría fallar el verify.

## Decisión

1. El parche base de `scripts/dashboard_alerts.py` incorpora `_floor_bp(v)`, que devuelve `NA` con `last=None` y aplica `%+.1f bp` cuando hay dato. Se usa en las dos líneas de formato del floor en `summary_baseline` y `build_brief` (antes, líneas 978 y 1296).
2. Se recongela el hash en `test_f3_freshness.py:1051`, `test_c2_options_shadow.py:18`, `test_u2_dictamen_fixes.py:30`, `test_c1_shadow.py:19`, `test_u1_dashboard_integration.py:35` y `test_exclusions.py:24`. Las seis líneas llevan este comentario literal.

> ```text
> # t417u · orden expresa de Sander 29-nov-2026: dashboard_alerts.py se descongela solo para formatear como NA un floor sin dato (last=None); sin cambio de método. Hash 5b2ff39a → 9fa220df.
> ```

3. En `vps/metals_vps.py`, el scrub vacía la cadena de `data/options/canonical` y conserva el `.gitkeep` versionado. Para el verify de las filas 11 y 12, `verify_workspace` prepara cada fichero con la copia de `data/alerts/private/` que se empujó al privado, si existe. Cuando falta esa copia, usa el path público del workdir.
4. La copia `infra/vps/bin/metals_vps.py` de g8-macro-data se alinea en un PR aparte, como en t399u (#72). Allí, `infra/vps/tests/test_t399u_metals_walls_private.py` fija el blob `1b1c8034` del runner. Cambiar esa línea requiere orden literal de Sander.

## Sin cambios

Fórmulas, umbrales, calibraciones, `BRIEF_KEYS`, `SHARED_KEYS`, `private_data.py`, workflows, timers y el resto de tests. t417u conserva el contenido de `dashboard_alerts.py` del parche base. Las pruebas usan fixtures sintéticos.

## Pruebas

- `tests/test_t415u_metals_shadow_fix.py` (nuevo, 8 tests, fixtures sintéticos): los 8 pasan.
- Suite completa `python -m unittest discover -s tests -p 'test_*.py'` (box, Python 3.13): 1549 tests (base `main`: 1541). En la rama y en la base fallan los mismos 6, con `FileNotFoundError` porque el checkout no trae `data/OPTIONS_SURFACE.json` (4) ni `data/CME_OPTIONS_C1_shadow.json` (2); no están en git y no se crean. Ninguna regresión; ningún test existente tocado salvo las 6 líneas del hash.
- Simulación local de los pasos pull → refresh → proyección → push privado → verify con los ficheros reales del turno del 28-nov (solo nombres y rc; nada se guarda):
  - código de `main`: refresh rc=1; verify `differ: data/alerts/state.json`;
  - `metals_vps.py` nuevo con el `dashboard_alerts.py` viejo (refresh falla): `verify_workspace` = brief público, state privado; verify rc=0;
  - rama completa: refresh rc=0; brief y state desde `data/alerts/private/`; verify rc=0.
- Tests de `infra/vps` de g8-macro-data en local: 208. Base: 1 error previo (`test_dispatch_prod`, falla al importar). Con la copia alineada de `metals_vps.py`: además falla `test_t399u_metals_walls_private.test_runner_blob_matches_pipeline` (fija el blob `1b1c8034`); pendiente de orden literal de Sander.

## Siguiente

Claude revisa y Sander ordena la fusión. La instalación está prevista para el lunes 30-nov antes de las 23:45 WAT. `dashboard_alerts.py` llega cuando el job hace fast-forward de su clon de trabajo a `origin/main` al arrancar. Tras fusionar el PR de g8-macro-data, `metals_vps.py` se instala en `<srv>/` por bundle con `deploy.sh --only-files infra/vps/bin/metals_vps.py`.

Se mantiene el horario de los turnos. El primero con el arreglo será metals-shadow del lunes a las 23:45 WAT. Antes, usd-factor a las 16:30 y 18:30 WAT ya puede regenerar el brief público si el PR está fusionado.
