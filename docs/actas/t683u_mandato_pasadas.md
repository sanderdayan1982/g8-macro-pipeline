# ACTA t683u · mandato permanente y pasadas de ENZO · 13-dic-2026

Orden: t683u (Sander, 13-dic-2026 13:02 WAT), con t684u (13:13 WAT). Texto literal: docs/MANTENIMIENTO_ENZO_t683u.md.

## Qué queda montado
- **Chequeo por código de cada pasada** (sin LLM): `pasada_g8.py` en el box de ENZO. Reutiliza health.json (g8-macro-pipeline), estado.json del vigilante (g8-macro-data), contadores.py, quality.json y logs/<ccy>/refresh_gate.json de las 8 divisas de mesa-macro-fx, los CSV publicados del pipeline, h41_liquidity.json y dts_nowcast.json, y una sonda de solo lectura al VPS (unidades g8-* FAILED y disco). Autotest con fixture fija (t634u): 8/8 PASS.
- **Reglas**: cada serie cuenta una vez (clave única compartida con contadores.py); PROXY nunca es fresco; DISABLED, private_panel_access ACCESS_REQUIRED, EXCLUDED y retenidas con dato al día son informativos (t681u); nada se marca «arreglado» si no está fresco en el dato publicado de la misma ejecución; nunca se imputa ni «-» es 0.
- **t684u**: GBP_BILL_6M y ACM_G8_GBP van en ❌ como «hueco de fuente BoE; revisión 18-dic y 4-ene», una vez cada una, nunca en 🙋.
- **contadores.py** deduplica igual (antes 8, después 4 con el mismo health.json).
- **Telegram**: un mensaje por pasada por el mecanismo de aviso del VPS que usa enzo-ops (enzo_ops.telegram); prueba en seco hecha sin enviar nada.
- **Pasadas** (rutinas de ENZO, hora de Malabo): dom 21:00; lun–jue 05:00, 13:00, 21:00; vie 05:00 y 13:00 (con resumen semanal). Entre vie 13:00 y dom 21:00 WAT no se dispara ninguna (comprobado por código para el fin de semana 18–20 dic). El vigilante por código del VPS sigue corriendo.

## Prueba de hoy (13-dic 13:16 WAT, no enviada)
Fresco 628 de 659 feeds; rojo 31 (30 ❌ y 1 🙋). Contadores: 4, todos dentro de la lista de la pasada.

## Límites
Solo documentación: no cambia cálculos, señales, votos, umbrales ni datos. Sin secretos, IP, host ni rutas del VPS.

## t687u (13-dic-2026 13:36 WAT) · aplicado
- Texto literal añadido como anexo a las instrucciones de mantenimiento (prevalece sobre lo anterior).
- Reporte: nunca preguntas técnicas; el texto del Telegram se genera sin signos de pregunta (autotest).
- Escalera de decisión: fuente oficial (URL en el acta) → opción prudente («sin dato» visible con fecha, ningún blanco o «-» a 0, sin tocar señales, votos, umbrales ni fórmulas) → hecho, en acta y en 🔧 como «decidido por defecto: …».
- Metodología: nunca en 🙋; una línea por propuesta en la lista «Propuestas de metodología», que solo sale en el resumen del viernes 13:00.
- 🙋 solo para la contraseña o el código del móvil de Sander, su clave de administrador del VPS o un pago, en una línea para un trader. Único 🙋 vigente: ejecutar el procedimiento del VPS con su clave g8_admin. Token, LGFA NZD, «Loans» del BoJ y GBP 6M ya no van en 🙋 (t684u–t686u). Seguridad que no se pueda arreglar va en ❌ con su respaldo.
- pasada_g8.py rechaza por código cualquier 🙋 de otro tipo (13/13 PASS en el autotest con fixture fija).
