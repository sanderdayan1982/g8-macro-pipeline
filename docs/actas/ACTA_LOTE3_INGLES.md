# ACTA · Lote 3 · Dashboard en inglés y contador de incidencias (24-dic-2026)

**Orden literal de Sander (24-dic-2026):** «SI PASALO A INGLES TODO , Y TAMBIEN VE CREANDO UNA GUIA DE REPARACION PARA MI BOT ENZO ENGINEER […] OK PROCEDE CON TODO EN INGLES .»
La pregunta que contesta: «¿Paso el dashboard a inglés, actualizando también los tests que fijan el texto en español?»

## Qué cambia
1. **Texto fijo** de `docs/index.html`, `docs/js/health.js`, `charts.js` y `data-loader.js`: inglés. Decimales con punto.
2. **Frases que llegan dentro de los JSON** (brief, health, factor, calendario, opciones): las traduce `G8EN` en pantalla. Una frase sin regla se muestra tal cual.
3. **Contador de incidencias:** separa `TO CHECK` (dato atrasado o fallo real) de `RETRY` (dato en su fecha; solo falló el último intento). Los dos grupos se cuentan y se listan.
4. **Lector de ARGOS** (`argos_rates.py`, `argos_render.js`): acepta los dos idiomas. Con los mismos datos y reloj, sus cifras salen idénticas; solo cambian palabras de estado (atrasado→late, último→last, lectura→reading, mensual→monthly).
5. `dashboard_render_check.cjs`: busca los textos nuevos.

## Qué NO cambia
Motores, fórmulas, umbrales, señales, ficheros de datos, mensajes de Telegram. `dashboard_alerts.py`, `s01b.py` y `usd_factor.py` siguen congelados.
`lagTag` está en la lista de funciones protegidas: solo cambia su texto de ayuda.

## Tests
Los tests que fijaban texto en español pasan al texto inglés, cada línea con su comentario de orden. Ninguna cifra ni regla esperada cambia. Nuevo: `tests/test_lote3_english.py`.

## Retoques tras ver la página privada (24-dic-2026, v2.8.1)
Captura de la privada enviada por Sander. Solo pantalla; ningún cálculo cambia:
- Frase «N rendimientos válidos del contrato» (solo visible en la privada) → inglés; `PIN≤0.5%` con punto.
- Tabla IV30-G8: RV21, VRP y Regime quedaban fuera de la pantalla sin desplazamiento. Ahora caben o se desplazan.
- Metales: «RICH vs fair» salía del z y contradecía a DEV (plata: z +0.13 con precio 13.2 % por debajo). Ahora «vs own history».
- Línea DAILY (B2): se avisa de que el z diario y el semanal van en escalas distintas (oro: +0.99 el martes 22, −0.24 el 21 y el 23).
**Pendiente de decisión del propietario (metodología):** unificar la escala del z diario B2.

## v2.8.2 (24-dic-2026): tabla IV30-G8 con datos reales
Segunda captura de Sander: con los textos reales, Regime seguía cortado y quedaba «día de cambio de contrato excluido».
La v2.8.1 se había probado con datos inventados más cortos. Ahora el flujo 1d/1w va en dos líneas y la frase entera sale en inglés. Probado con los ficheros reales de opciones, en local.
