# ACTA LOTE 4 · Segunda auditoría de Astra (v2.9.0, 24-dic-2026)

**Orden literal de Sander (24-dic-2026):** «Sí, hazlos», a la pregunta «¿Hago los seis arreglos y los publico en las dos páginas?».
La auditoría es de solo lectura, sobre v2.8.3. Todas las cifras que se repitieron salieron iguales.

| # | Qué confundía | Qué hace ahora |
|---|---|---|
| 1 | El diferencial y los niveles de al lado podían ser de días distintos (GBP 5,04 del 17 y USD 5,03 del 23, diferencial +5 pb del 17). CHF no salía en la lista de fechas | §00 y §01: la fecha (MM-DD) va junto a cada diferencial, en ámbar si va más de un día hábil por detrás de USD. CHF (SNB) entra en la lista |
| 2 | «REVERSION [REVIEW]» en el resumen con el régimen de los metales sin validez | «REGIME NOT VALID (no cointegration) · z … for analysis only» cuando `regime_valid` es falso |
| 3 | «twin POS PASSED» en la cabecera sin antigüedad | «twin POS PASSED · 86 d ago», en ámbar a partir de 30 días |
| 4 | Banda COMÚN con percentil 87 | «confirmed» y «CANDIDATE DISPERSED 1/3» |
| 5 | Las estimaciones no se comparaban con el dato oficial | `data/est/EST_LOG.csv` guarda lo publicado y `EST_TAILS.json → score` mide el error |
| 6 | README en v2.7.1 | v2.9.0 |

## Decisiones
- **Motores congelados sin tocar:** `dashboard_alerts.py` y `usd_factor.py` conservan su huella. Lo de metales se cambia en la página, así que
  `brief.json` y Telegram conservan el texto anterior.
- **Contador de la banda:** `scripts/tools/usd_factor_candidate.py`, llamado por el paso que ya corre detrás de `usd_factor.py` en el VPS y
  en Actions. Repite el mismo bucle; si no obtiene la banda publicada, no escribe nada. La página enseña la candidata sin contador si falta.
- **Archivo de estimaciones:** solo crece. Una fila la primera vez y otra si cambia 0,1 pb o más. Se puntúa la **primera** estimación de cada
  fecha contra el oficial, y contra repetir el último dato oficial. Las filas ACM con la curva arrastrada no cuentan como dato oficial.
  Incluye AUD 2Y/10Y/BE del nowcast P-8. Lo empieza a medir en la próxima publicación del BoE y de la RBA.
- Un fallo al medir no puede quitar la estimación, y un fallo en la candidata no puede impedir que se retire el bloque con licencia.

## Qué NO cambia
Fórmulas, umbrales, modelos, votos, señales y valores publicados. Ningún test existente se ha cambiado.

## Pendiente
Ficha de par (página privada): lote aparte, solo con orden. Escala diaria del oro y la plata: decisión del propietario.

## Tests
`tests/test_lote4_auditoria_astra.py`.
