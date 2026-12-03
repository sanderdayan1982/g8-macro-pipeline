# ACTA T469U — usd-factor: verify privado contra privado y rc≠0 que hace fallar la unidad

**Decisión:** Sander, 3-dic-2026 19:05 WAT, orden t469u (respuesta a t468u p.4): «1 y después A, en el MISMO PR». PR contra `main`, sin fusionar; head y CI para la revisión de Claude. Hecho con Codex permitido; sin Claude Code.

## Hallazgo (t468u p.4, solo lectura)

`private_data.py verify --rows 11,12` da rc 1 en `g8-usd-factor` todos los días hábiles desde el 26-nov 16:30 WAT (último rc 0: 25-nov). Es un falso positivo: desde t385u (`apply_public_alerts` también en éxito) el workdir tiene la proyección pública de `brief.json` y `state.json`, y al repo privado se sube la copia completa de `data/alerts/private/`. El verify comparaba una con otra. Comprobado con los turnos del 3-dic 16:30 y 18:30 WAT: `public_projection(privado) == público`; solo cambia `walls`. La unidad salía en rc 0 porque el bloque del verify (`vps/usd_factor_vps.py`) era continue-on-error (copia de t297u) y no anotaba nada en `out["errors"]`; `main()` solo devuelve rc 1 si hay errores.

## Cambios

1. `vps/usd_factor_vps.py`, parte 1 (igual que `metals_vps.py`, t417u): `verify_workspace()` copia, para cada fichero de las filas 11 y 12, la copia de `data/alerts/private/` si existe y, si no, el path público. El verify va con `--workspace` y compara privado contra privado. La comparación no cambia en nada más.
2. Parte 2, opción A: un verify con rc≠0 se anota en `out["errors"]` (`verify_error`) → `main()` devuelve rc 1 → la unidad falla de verdad y salta `g8-alarm@` (`OnFailure=` de `g8-usd-factor.service`). El error se anota antes de los registros, y la publicación pública y privada ya ha salido. Si el verify ni llega a correr, también se anota. Los registros (`verify_usd_factor`, `usd_factor_steps`) y sus pushes siguen en continue-on-error.
3. Journal sin suprimir: `verify_step()` escribe en el journal la salida del verify, pero solo líneas de forma conocida: `compared=N same=N differ=N`, `differ:`, rutas `data/…` y mensajes fijos de `private_data:`. Cualquier otra línea se cuenta como «omitidas». `cmd_verify` solo imprime cuentas y rutas (`scripts/tools/private_data.py` L596-642); el filtro garantiza que, aunque cambiase, no llegarían cifras ni contenido al journal.
4. `step_alarm record … --detail` lleva `differ=<rutas>` (≤300 caracteres, rutas enteras). `scripts/ingest_watch.py` (`_verify_alert_text`): para los pasos `private_verify_*` el Telegram dice qué ficheros no coinciden y que no se restauró nada; ya no dice «salidas restauradas». Solo sale texto con forma de ruta; ninguna cifra. Los demás pasos conservan su texto. Al desplegarse, el aviso activo de `verify_usd_factor` cambia de texto y se reenvía una vez si aún falla; tras la parte 1 el verify da rc 0 y se cierra con el siguiente registro OK.
5. `.github/workflows/usd_factor.yml`: **se alinea**. Ya no tiene `schedule:` (solo `workflow_dispatch:`, `test_t357u_usd_factor_vps.py`), pero puede lanzarse a mano y tendría el mismo falso positivo (`public-alerts` proyecta antes del verify y el push privado usa `--from-private-copies`). El paso «Private data verify» arma `$RUNNER_TEMP/verify_ws` con las copias de `data/alerts/private/` y verifica con `--workspace`. Mantiene continue-on-error y el orden record/publish/`exit "$rc"` (semántica del workflow sin cambios).

## Sin cambios

`private_data.py`, `metals_vps.py`, `g8_port_run_vps.py`, `daily_update.yml`, `test_cme_options_private_status.py`, timers, unidades, `deploy.sh` y todos los tests existentes. Sin cifras CME/ICE: fixtures sintéticos.

## Riesgo latente anotado (orden t469u p.3): g8_port

`g8_port_run_vps.py` (g8-macro-data, `infra/vps/bin/`, L372-391) llama al verify sin `--workspace` y con continue-on-error. Hoy da rc 0 porque ese job no llama a `apply_public_alerts` y el push de las filas 11 y 12 copia el path público, así que se compara público con público. Si algún día proyecta como usd-factor y metals, tendrá el mismo falso positivo, y seguiría escondido. `g8_port_run.yml` L174 igual. No se toca.

## Instalación (pendiente, con la llave de Sander)

- `vps/usd_factor_vps.py` es el runner que `deploy.sh` instala desde la copia de g8-macro-data `infra/vps/bin/usd_factor_vps.py` (root:root 0755, `install -o root -g root`; t401u: `g8` no puede escribir el código). No es instalable sin root.
- La copia de g8-macro-data no se ha tocado: `infra/vps/tests/test_t386u_usd_factor_public_brief_guard.py` fija el blob `ca98eb11` del runner (`EXPECTED_BLOB`). Actualizarlo es modificar un test existente y requiere orden de Sander con comentario literal. Blob nuevo: `eba2e2d1`. Texto propuesto:

> t469u · orden expresa de Sander 3-dic-2026: la copia de usd_factor_vps.py del VPS se alinea con la del pipeline tras el PR de t469u (verify privado contra privado y rc≠0 que falla la unidad). Blob ca98eb11 → eba2e2d1.

- Con esa copia fusionada y el pipeline fusionado: bundle + `deploy.sh --only-files infra/vps/bin/usd_factor_vps.py` (único fichero; está en `ONLY_FILES_BIN`). `ingest_watch.py` y `usd_factor.yml` no necesitan instalación root: se leen del clon del pipeline.
- Después: un turno normal de usd-factor (L-V 16:30 o 18:30 WAT) con rc 0 y verify rc 0, sin relanzar.

## Pruebas

Ver el PR (tests nuevos en `tests/test_t469u_usd_factor_verify_private.py`: verify OK con privado recortado/público; verify distinto → rc 1 y unidad falla; Telegram sin cifras).
