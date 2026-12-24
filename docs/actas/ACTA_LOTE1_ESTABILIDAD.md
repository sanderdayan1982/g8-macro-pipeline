# Acta LOTE1 · estabilidad y exactitud del Macro Pipeline (24-dic-2026)

Orden expresa de Sander, 24-dic-2026: «SI , TE DOY PERMISO PARA LOS 4 PERMISOS» (publicar y mover la página privada; 10Y verdadero de
Canadá; descongelar `dashboard_alerts.py` para dos arreglos; estimación diaria GBP y AUD, que irá en su propio lote).

## Diagnóstico
- `stats.bis.org` responde 503 desde el 23-dic por la noche. Los cinco pasos BIS iban antes de §01 y gastaron 737-773 s
  (lo normal: 27-108 s). Las ejecuciones del 24-dic 02:01, 04:29 y 05:53 omitieron 14, 9 y 9 pasos: ACM, reales y
  estimación diaria AUD.
- ACM EUR se rechazó porque la ventana de 5 años soltó la fila del 24-dic-2021 sin entrar una nueva.
- `(2.77 - 2.75) * 100 = 2.0000000000000018`: CAD salía TIGHT y USD AMPLE con el mismo +2 pb.
- «rates» publicaba la fecha más nueva y tapaba la pata más vieja (GBP del 17-dic).
- CRD_G8 llega en partes desde v1.1.0; el lector solo tomaba la última y dejaba estados vacíos.
- XCCY_OIS_SHADOW se integró en XCCY_G8 v3.1.0 y seguía contando 8 faltas por sesión.
- RY_G8_CAD.NOM10 era BD.CDN.LONG (~30 años): 4,17 % frente al 10Y oficial de 3,73 % (22-dic-2026).

## Cambios
1. `daily_update.yml`: el bloque BIS pasa al final de la descarga. Si el primero falla, los demás hacen un intento.
2. `g8step.Guard.reconcile`: si ACM se repite sin dato nuevo y solo salen de la ventana hasta 5 filas viejas, se
   conserva el fichero anterior y no cuenta como incidencia. `validate` no cambia: la regla de no recortar sigue igual.
3. `index.html` §02 (`row`): el diferencial se redondea a 4 decimales de pb. `spreadSeries` y los umbrales 2 y 10, sin cambio.
4. `scripts/dashboard_alerts.py`, descongelado por orden expresa solo para esto: el mismo redondeo en `floor_badge`, y
   `as_of` con `rates_oldest`, `rates_oldest_ccy` y `rates_by_ccy`. La página enseña la fecha más vieja y su divisa.
   Hash 9fa220df → fefd4019 en seis tests, con la orden literal al lado. Umbrales y método sin cambio.
5. `votes_ingest`: CRD en partes completo; XCCY_OIS retirado desde la sesión 2026-12-23. Historial intacto.
6. **Metodología, autorizada por la orden anterior:** `build_cad` usa BD.CDN.10YR para NOM10. REAL10 y BE10 no cambian
   (LONG − RRB, ~30 años) y siguen marcados PROXY_LT_TENOR. En CAD, NOM10 deja de ser REAL10 + BE10.

## Fuente
Bank of Canada, Valet, grupo `bond_yields_benchmark` (consultado el 24-dic-2026):
https://www.bankofcanada.ca/valet/observations/group/bond_yields_benchmark/csv

## Tests
`tests/test_lote1_estabilidad.py`. En los existentes solo cambia el hash de `dashboard_alerts.py`.
