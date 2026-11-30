# Acta t431u / t432u · cme_options con un solo escritor (dispatcher del VPS).

- **Órdenes.** t431u (Sander, 30-nov-2026 14:30 WAT) y t432u (Sander, 30-nov-2026 15:20 WAT).
- **Motivo (incidencia 18).** El cron de GitHub de `cme_options.yml` llegaba horas tarde y duplicaba las ejecuciones que el dispatcher del VPS activaba mediante `workflow_dispatch` a las 13:30Z y 17:00Z.

## Comprobación previa (solo lectura)

- En el repositorio `g8-macro-data`, bajo `infra/vps/launcher`, el `dispatch_schedule.json` del VPS define `cme_options_1` con `30 13 * * *` y `cme_options_2` con `0 17 * * *`, iguales a los dos crons que tenía el YAML.
- Desde el 22-nov hay exactamente un `workflow_dispatch` por turno. Ningún workflow de GitHub lee `mac/dispatch_schedule.json` y no hay un segundo dispatcher.

## Cambio y tests

- Se quita solo el bloque `schedule:` de `.github/workflows/cme_options.yml`. Se conservan `workflow_dispatch`, los permisos y los pasos. El colector no cambia. Hash del YAML `1d249e64` → `522085a1`.
- Se actualiza el hash en `tests/test_exclusions.py`, `tests/test_u1_dashboard_integration.py`, `tests/test_u2_dictamen_fixes.py` y `tests/test_c2_options_shadow.py`.
- `tests/test_p12_mac_dispatch.py` añade `DISPATCH_ONLY = {"cme_options.yml"}`. D6 exige que ese YAML quede sin crons y mantiene la comprobación anterior para los demás workflows. Comentario literal de la orden expresa:

```python
# t431u · orden expresa de Sander 30-nov-2026: cme_options.yml queda solo con workflow_dispatch; el dispatcher del VPS es el único escritor, así que el yml no tiene crons que comparar.
```

- `mac/dispatch_schedule.json` y `tests/test_cme_options_private_status.py` quedan intactos.
- **Vigilante.** `cron_cme_options` (`freshness_targets.json`) ya cuenta las ejecuciones exitosas de `workflow_dispatch` mediante `_RUN_EVENTS` en `freshness_watch.py` y tiene sus propios crons. No requiere cambios.

**Estado. PR SIN FUSIONAR. NO FUSIONAR sin orden de Sander.** Sin lanzamientos manuales de `cme_options`.
