# Acta t431u · TONA con un solo escritor

- Sander aprobó la opción A el 30-nov-2026. Tras la instalación, la unidad `g8-tona-daily` del VPS será el único escritor de `data/TONA.csv`.
- La unidad corre de lunes a viernes a las 03:30 WAT. Reintenta una vez a las 06:30 WAT solo si no hubo dato nuevo a las 03:30 y publica como máximo una vez al día.
- La unidad del repositorio privado usa `G8_INGEST_EXECUTOR=vps-prod` y publica con commits `[vps-push] tona ... [skip netlify]`.
- Se retiran el paso y la línea de resumen de TONA en Daily, la descarga en Intraday (`ASIA`) y la descarga en Feed Recovery (`ALL`).
- `ingest_watch` vigila el puntero `vps-prod__fetch_tona.json` a partir de la activación en `executors.csv`. El plazo de aviso vence a las 07:15 WAT.
- El retiro de `fetch_tona` de Actions en `sources/actions_jobs.csv` queda PENDIENTE de una orden expresa del propietario para modificar el fixture de `tests/test_actions_watch_integration.py:35` y debe incorporarse antes de que transcurran 96 h desde el último registro de Actions (`finished_utc` del puntero `actions__fetch_tona.json`) para evitar que `ingest_watch` emita el aviso de silencio para `fetch_tona` de Actions. El informe de frescura incorpora el VPS y conserva el historial.
- Se mantienen el colector, los umbrales, las reglas de frescura y la metodología.
- Los tests existentes quedan intactos. Los controles de esta migración están en un archivo nuevo.
- La instalación con la llave y la fusión de ambos PR quedan pendientes para el mismo momento.
- Este PR queda sin fusionar.
