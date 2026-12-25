# ACTA v2.9.7 · 25-dic-2026

Orden de Sander: «ESTO DICE ASTRA HAZ LOS ARREGLOS», después de la pregunta «¿Pongo la prima del dólar al día con el Tesoro y publico los tres arreglos?».

**1. Ficha de pares (repo privado).** Bastaba el correo de un solo módulo para decir «PARTIAL CHECK · NO OBJECTION». Ahora hacen falta el RTF10 de las dos divisas, la PSI de la comprada y el calendario de reuniones de las dos, vigente. Lo que falte se nombra y el resultado es NOT VERIFIED. Los bloqueos y las objeciones se mantienen. Votos y umbrales no cambian; RISK sigue fuera por orden de Sander.

**2. Prima del dólar (`acm_g8.py`).** El 5 y el 10 años venían solo de FRED, que copia la curva del Tesoro una o dos sesiones después. Se conserva FRED y se añaden los días posteriores que ya publicó el Tesoro, con los dos plazos y solo si ambas fuentes coinciden en sus días comunes. Comparación 2022–2026: 1.242 días de 1.242 idénticos. Si el Tesoro falla, queda FRED. La fórmula no cambia; los valores pasados se mueven como mucho 0,2 pb, por el recálculo diario de siempre. Nuevo hash en `tests/test_feed_recovery_acm_observed.py`.

**3. Brief.** GBP (rendimiento, real, inflación y prima) y AUD (prima) muestran la misma estimación diaria que §01, con EST y el último valor oficial al pasar el ratón. Las diferencias contra USD siguen siendo oficiales, con su fecha.

**4. Fechas.** Una diferencia cuya parte del dólar es más antigua lo dice («12-23 · USD 12-22»). «Unexplained» avisa cuando el rendimiento es más nuevo que el modelo.
