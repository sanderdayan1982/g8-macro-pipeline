# ACTA T20DIC-PIPE — auditoría de los 6 dashboards: parte del Pipeline (20-dic-2026)

OK del propietario en el chat: «arréglalos todos de manera institucional».

## Hallazgos y decisión
1. **POS twin-test** «PASSED (60 barras)»: la ventana comparada es 2026-08-25→2026-09-29 y en diciembre se leía como
   vigente. → §00 muestra «ventana from→to (hace N d)» y, con más de 30 d, el PASSED sale en ámbar. Es solo
   presentación en `docs/index.html`: el estado del brief no cambia. `scripts/dashboard_alerts.py` está congelado por
   hash (test_c1/f3/u1/u2), así que no se toca.
2. **CAD_NOM_2Y / RY_G8_CAD OVERDUE** con causa `EJECUTADA_SIN_DESCARGA_DEL_FICHERO`. Verificado en la fuente primaria
   el 20-dic 09:00 UTC: BoC Valet `BD.CDN.2YR.DQ.YLD` llega hasta 2026-12-16 y aún no tiene el 17 ni el 18
   (https://www.bankofcanada.ca/valet/observations/BD.CDN.2YR.DQ.YLD/json?recent=5). Es un retraso de la fuente, no
   del descargador. La etiqueta sale mal porque el side-write `acm_g8.persist_extra` no deja línea en
   `data/_ingest/evidence/CAD_NOM_2Y.csv.jsonl`. **Sin cambio**: `acm_g8.py` es motor congelado por hash. Queda como
   propuesta de ingeniería (evidencia del side-write, sin tocar el ACM) para el resumen del viernes.
3. **SONIA expected_obs = T−2**: correcto. El canal gratuito IADB del BoE es T+2 10:00 Londres (regla verificada
   2026-10-04 en `sources/freshness_rules.csv`). La auditoría lo marcó por error.
4. **GBP_BILL_6M / ACM_G8_GBP**: sigue vigente la regla t684u (SOURCE_GAP con fecha, revisión 4-ene). Sin cambio.

## Pruebas
`tests/test_t20dic_pipe.py`. Tests protegidos (u1/u3/exclusions) OK en local. Los 6 errores de opciones locales
existían antes del cambio: faltan los ficheros privados CME (`OPTIONS_SURFACE.json`, en g8-macro-data). En CI, que sí
los tiene, el smoke de `main` estaba en verde (run 50596732242).
