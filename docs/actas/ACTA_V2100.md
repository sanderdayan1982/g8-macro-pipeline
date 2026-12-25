# ACTA v2.10.0 — clasificación en §01 y §01-b, y cola del repo en §08 (25-dic-2026)

Órdenes de Sander, 25-dic-2026:
- «SERIA TENER GANADORES Y PERDEDORES O RANKING DE MAS FUERTE A MENOS FUERTE DENTRO DE LA SECCION 1 Y 1b».
- «ESTO PONLO», sobre la cola del repo.

## 1 · Clasificación (`docs/js/rank.js`)
Solo ordena lo que las dos secciones ya enseñan. No hay dato nuevo, nota combinada, voto ni señal, y ningún motor lo lee.
- §01: cinco escaleras (rendimiento, senda de tipos, real, prima por plazo, breakeven) en 1 semana, 1 mes o nivel. Cifra = cambio propio menos la media de las otras siete.
- Una sola fecha de inicio y de fin por columna. Quien va más de 5 días por detrás queda fuera con su motivo.
- Menos de 2 pb es empate (el mismo mínimo de lectura de §01-b).
- GANADORA: dos o más de rendimiento, senda y real suben frente al G8 y ninguno baja. PERDEDORA: al revés. Si el rendimiento sube sobre todo por prima por plazo, va aparte: RISING FOR THE WRONG REASON.
- No se comparan: CHF en real y breakeven (no hay bonos indexados); GBP en nivel de real y breakeven (usa RPI). CAD, marcado LONG.
- §01-b: escalera de divisas y de rendimientos a 22 sesiones; la tabla va de la divisa más fuerte a la más débil. ARGOS lee `#s01b-panel`, que no cambia.

## 2 · Cola del repo (`data/flows/US_REPO_TAIL.csv`)
P99 − SOFR, Fed de Nueva York, diario desde 2023. TradingView no tiene los percentiles. Sin umbral y sin voto. Descriptivo, 992 días: mediana 9 pb; máximo, 52 (19-sep-2024). El 30-nov-2026, con SOFR−IORB en +13, la cola seguía en 7: aquel encarecimiento fue general, no de unos pocos. Las dos medidas dicen cosas distintas.
