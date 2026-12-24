# ACTA · Telegram, resumen y página con el mismo texto (v2.9.1, 24-dic-2026)

**Orden literal de Sander (24-dic-2026):** «TAMBIEN DEBES REPARAR ESTO , TODO EL SISTEMA DEBE ESTAR ALINEADO : El resumen que llega por
Telegram conserva el texto antiguo de los metales, porque ese programa está congelado.»

Con esa orden, `scripts/dashboard_alerts.py` se descongela **solo para el texto** (huella `fefd4019` → `61a22cc2`).

| Dato | Antes (Telegram y `brief.json`) | Ahora |
|---|---|---|
| Metal con `regime_valid` falso | `XAU z +0.98 REVERSION [REVIEW]` | `XAU RÉGIMEN NO VÁLIDO (sin cointegración) · z +0.98 solo para análisis [REVIEW]` |
| Factor USD con otra zona candidata | `dispersión COMUN p87.3` | `dispersión COMUN confirmada, candidata DISPERSO 1/3 (p87.3)` |

- El mismo texto sale en el aviso de cambio, en el primer mensaje, en `brief.json` y, traducido al inglés, en la página.
- Si el régimen es válido o no se sabe, el texto es el de siempre. Si no hay cuenta de la candidata, también.
- `state.json` guarda además `regime_valid` y `coint_ok`. Que aparezcan no dispara ningún aviso.
- La página conserva su arreglo de la v2.9.0 para cuando le llegue un `brief.json` anterior.

## Qué NO cambia
Umbrales, histéresis, cuándo se avisa, `regime_valid`, la z, los votos y las señales.

## Tests
La huella nueva está en los seis tests que la vigilan, con la orden literal al lado: `test_c1_shadow`, `test_c2_options_shadow`,
`test_exclusions`, `test_f3_freshness`, `test_u1_dashboard_integration` y `test_u2_dictamen_fixes`. Nuevo: `tests/test_telegram_alineado.py`.
