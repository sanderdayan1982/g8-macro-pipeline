# Acta · Reauditoría de v2.9.5 (Astra) y página v2.9.6 · 25-dic-2026

**1. Salud daba 2/3/4 al abrir y 1/4/4 al recargar con el mismo `health.json` (01:45:08).** Confirmado y explicado: no hubo dato nuevo ni regla dependiente del reloj. `docs/js/*` se servía con `max-age=3600, stale-while-revalidate=86400` y sin huella: la primera carga tras publicar usó el `health.js` anterior a la corrección de SWPT (PR 218) y la recarga, el nuevo. Arreglo: cada programa y estilo lleva la huella de su contenido (`js/health.js?v=…`, `scripts/tools/stamp_assets.py`) y una prueba exige que esté al día. La política de caché de `netlify.toml` no cambia.

**2. GBP 1Y/2Y/5Y/10Y en ERROR con el dato en su fecha.** Una sola causa compartida: `fetch_gbp_bills.py` falla si la curva tiene más de 7 días, sin mirar la pausa navideña oficial de la BoE (reanuda el 4-ene-2027), que Salud sí aplica desde `sources/calendars.csv`. Ahora consulta el mismo calendario antes de fallar. El límite de 7 días no cambia y vuelve a mandar en cuanto falte una curva exigible o si el calendario no se puede leer. El 6M queda como hueco de fuente (la BoE no publica el 0,5Y), no como fallo de descarga.

**3. La tabla de Salud decía LATE o ERROR y el resumen, esperando o reintento.** Ahora la tabla usa la misma palabra (WAITING / RETRY) y da el motivo. En España–Alemania dice que es un cálculo que espera a la fuente atrasada.

**4. Cabecera de tipos.** Sin cambio: ya da la fecha más reciente y, al lado, la divisa más antigua con la suya. El corte de la comparación de 22 sesiones figura en cada fila de §01-b.

**5. Rendimiento real EUR (se esperaba el 24 y luego el 23).** Correcto: el Bundesbank no publicó el 24-dic; la expectativa sale del calendario, no de un dato nuevo.

**6. Auditoría privada de las 04:00 (rótulos).** «new money buying/selling» pasa a «price and OI fit new … longs/shorts»: el interés abierto no identifica quién inicia. El reloj de la cabecera se llama LAST RUN. En la ficha de pares (repo privado): «PARTIAL CHECK · NO OBJECTION» con la fecha del cierre y lo que se comprueba; aviso cuando las dos divisas acaban en días distintos; «vs G8 median»; E21 con su ventana de 21 sesiones; fecha de beta y volatilidad. El régimen RISK sigue fuera de la ficha por orden de Sander del 25-dic. Alinear las ventanas y unificar la referencia relativa quedan para el rediseño de la ficha, después de la matriz de escenarios.

**7. Opciones (§06b, solo página privada).** Por orden de Sander del 25-dic («PROCEDE») salen dos columnas repetidas: el percentil a 252 sesiones, igual a Pct IV, y el cambio a 5 sesiones del RR, igual a ΔRR 1w. Comprobado en las seis divisas. Los campos siguen en el fichero de datos; el régimen usa el percentil.

Sin cambios de motor, votos, pesos, umbrales ni señales.
