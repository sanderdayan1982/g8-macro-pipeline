# ACTA V2.9.9 — §08 Quién compra la deuda de EE. UU.

**Fecha:** 25-dic-2026 · **Orden de Sander:** «LAS OTRAS PROCEDEN SIN PROBLEMA … PRIORIDAD MAXIMA DATOS DIARIOS AUNQUE SEAN PROXIES HONESTOS, Y EN SU DEFECTO DATOS SEMANALES».

## Qué entra
- `scripts/fetch_us_demand.py` + paso en `daily_update.yml` → `data/flows/US_AUCTIONS.csv`, `US_DEALERS.csv`, `US_DEMAND.json`.
- Sección §08 (`docs/js/us-demand.js`), tecla 8.
- Subastas de notas y bonos nominales a 2, 3, 5, 7, 10, 20 y 30 años (Tesoro de EE. UU., mismo día). Reparto indirectos / directos / dealers sobre lo adjudicado en competencia (sin SOMA ni minoristas).
- Posición neta de los dealers por vencimiento (Fed de Nueva York, saldo del miércoles, sale el jueves de la semana siguiente). Sin TIPS, letras ni notas variables.

## Reglas
- «vs usual»: media de las 12 subastas anteriores del mismo plazo. STRONGER = demanda ≥ media Y dealers ≤ media; WEAKER = las dos al revés; MIXED = una de cada. Es una descripción de signo, sin umbral.
- Percentil de los dealers: hasta 156 semanas anteriores. El dorado (p90 / p10) es solo de pantalla.
- Un dato ausente queda vacío, nunca en cero. Si la semana exacta de hace 1 o 4 semanas falta, el cambio queda vacío.
- TO CHECK sale por el calendario de cada fuente: resultado de una subasta ya celebrada que no llega, o semana de dealers ya publicada y no recibida.
- No vota, no avisa por mercado y ningún motor lo lee.

## Lo que NO entra, y por qué
- **Tablero de capital por divisa (TIC) y dato propio EUR/CAD:** son mensuales y Sander pide diario o semanal. Se probaron sustitutos con la regla fijada antes de mirar (correlación ≥ 0,50 y sentido ≥ 65 % fuera de muestra). Ninguno pasa:
  - estimación con datos diarios oficiales (rendimientos, prima por plazo y divisa), 140 meses-divisa: correlación −0,12, sentido 51 %;
  - pasivos del Eurosistema con no residentes (semanal) contra la balanza de pagos: +0,01 y 43 %;
  - flujos semanales del MoF de Japón contra TIC: salidas a bonos +0,10 y 62 %; entradas a Japón +0,47 y 78 %.
- **ETF por país (participaciones diarias):** las condiciones de BlackRock prohíben leer su web con programas y las de State Street, redistribuir. No se usan.
- **Cola del repo (P99 − SOFR):** decisión de Sander pendiente.
