# ACTA · Huecos explicados y §01-b legible (página v2.9.3, 24-dic-2026)

**Orden literal de Sander (24-dic-2026):** «PORQUE TODAVIA HAY DATOS MAL ??», «LA SECCION 1b ESTA QUE NO DAN DESEOS DE ANALIZAR ASI DE VERDAD», «LA SECCION DE IV30-G8 · CME IMPLIED VOL · 25Δ SKEW · FUTURES OI , ESTA EN NA UNAVAILABLE TODOS TODOS». Orden permanente: «SIEMPRE QUE VEAS ALGUNA MEJORA YA SEA VISUAL O DE MOTOR O TECNICA APLICALA Y DILO».

| Qué se veía | Causa | Arreglo |
|---|---|---|
| `DQM 1 feed(s) STALE/DEAD` (GBP_ACM) | El Banco de Inglaterra no publica el punto de 6 meses desde el 7-dic, ni curvas del 19-dic al 3-ene. No hay avería | `health_derivatives` reconoce que el CSV termina en el último día completo (ya no hay filas FFILL). La página lo pinta en ámbar: «official source paused». Solo si `health.json` lo prueba; si no, sigue en rojo |
| NZD vs OCR en `NA` | El RBNZ deja ese tipo en blanco muchos días. El último real es del 16-dic | Se enseña el último diferencial real con su fecha. Nunca el proxy, nunca 0, sin voto |
| RV21, VRP y Regime en `NA` para todas | Tras el cambio trimestral de contrato, el nuevo tardaba 21 sesiones en tener dato: un mes ciego cada trimestre | `rv21_across_roll`: los días que faltan salen del contrato anterior. Cada rendimiento, dentro de un solo contrato; el día del cambio no cuenta. `rv21_field` no cambia y manda cuando tiene dato |
| §01-b ilegible | 13 columnas técnicas y tres filas por divisa | Tabla nueva: qué movió el 10 años, comparación contra las otras siete, y si la divisa acompaña. La tabla técnica completa sigue debajo, plegada |
| ES 10Y «to check» | El Banco de España solo ha publicado hasta el 21-dic y nadie dejaba constancia de haberlo mirado | Sonda `probe_bde_es10y_evidence.py` en la pasada diaria. No escribe la serie |

## Lo que no cambia
Motores congelados, umbrales, señal CTF, votos, series y Telegram. La lectura de §01-b es contexto. Sus dos márgenes (2 pb y 0,3 %) solo deciden qué palabra se escribe.

## Detalle de §01-b
«vs G8» = cambio propio menos la media de las otras siete. El franco (que `S01B.json` no da) sale de la propia cesta del dólar: −7 × USD menos las otras seis. Comprobado contra `ecb_rates.csv`. Las estimaciones GBP y AUD llevan ᵉ.

## Comprobación de RV21
Calculado con las liquidaciones reales de la sesión del 23-dic: salen las seis divisas (8–9 días del contrato nuevo y 12–13 del anterior). Las cifras son derivadas de datos CME con licencia y solo están en el repo privado.

## ARGOS
`argos_rates.py` lee las filas pintadas de §01-b y §02. Por eso la tabla nueva va en su propio hueco (`#s01b-board`) y el último dato real del NZD se pinta después, encima. Lo que lee ARGOS no cambia: NZD sigue siendo `NA · SIN DATO` cuando es proxy. Los tests de `argos_rates` pasan sin tocarlos.
