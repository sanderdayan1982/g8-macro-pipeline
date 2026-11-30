# Acta t430u · 30 de noviembre de 2026

- **Hallazgo.** La ejecución `46316620623` publicó `367760a4` sin `[skip netlify]`. Se aceptó una sola vez como caso (a).
- El segundo commit público, `f8821f51`, correspondía al registro de alarma (`step_alarm`) y ya llevaba `[skip netlify]`.
- **Decisión.** El commit público de `freshness_snapshot` lleva `[skip netlify]`.
- **Sin cambios.** Se conservan los disparadores, los permisos, el orden de los pasos y los dos archivos publicados.
- **Pruebas.** La prueba nueva comprueba el marcador, los archivos añadidos con `git add` y los disparadores.
- **Siguiente.** No se relanza el workflow. El PR queda sin fusionar.
