# ACTA · Guía de reparación de ENZO y `enzo_triage.py` (24-dic-2026)

**Orden literal de Sander (24-dic-2026):** «Y TAMBIEN VE CREANDO UNA GUIA DE REPARACION PARA MI BOT ENZO ENGINEER PARA QUE NO FALLE TANTO».

**Hallazgo.** Del 18 al 24-dic, los workflows de datos en rojo se debieron a webs lentas o que bloquean a GitHub. El 24-dic, un paso roto (`acm_g8`) dejó 9 pasos sin ejecutar y 16 avisos sobre datos que estaban en su fecha.

**Decisión.** `docs/GUIA_REPARACION_ENZO.md` y `scripts/tools/enzo_triage.py`, que solo lee `health.json` y `_ingest/latest`, y asigna a cada incidencia DEJAR, ESPERAR, RELANZAR, DESDE_VPS o ARREGLAR. Ninguna incidencia se oculta. Se añade una línea en `.github/agent/mantenimiento.md`.

**Sin cambios.** Motores, umbrales, health.json, workflows, permisos y mandato t683u/t687u.

**Pruebas.** `tests/test_enzo_triage.py`.
