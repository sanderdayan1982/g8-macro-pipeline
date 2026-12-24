# ACTA LOTE 2 · Estimación diaria de lo que falta en GBP y AUD (§01 y §01-b)

Fecha: 24-dic-2026 · Modelo: `EST_G8_V1` · Parámetros: `sources/nowcast_tails.json`

**Orden literal del propietario (24-dic-2026):** «SI , TE DOY PERMISO PARA LOS 4 PERMISOS». El cuarto permiso era:
estimar cada día lo que falta de GBP y AUD en §01 y §01-b, marcado EST y con su margen de error; la señal de §01-b sigue
usando solo datos oficiales.

## Problema
- El BoE no publica su curva unos días (última 17-dic, siguiente prevista 4-ene) y el punto de 6 meses falta desde el 4-dic.
  Con ese único punto ausente, el ACM de GBP se queda en el 4-dic aunque 1Y, 2Y, 5Y y 10Y sean oficiales hasta el 17.
- La RBA publica F2 una vez por semana: TP y RNY de AUD quedan hasta 6 sesiones atrás.

## Qué hace `scripts/est_tails.py`
1. **GBP, solo falta el 6M:** se reconstruye con 1Y y 2Y oficiales del BoE.
2. **GBP, falta toda la curva:** último dato oficial + variaciones diarias estimadas con la curva AAA del BCE y los Treasuries.
3. **TP y RNY:** mapa lineal del propio fichero ACM publicado. No se toca ni se recalibra `acm_g8.py`. Si el mapa de GBP deja
   de ser exacto (> 0,5 pb) el estado es `MAP_NOT_EXACT` y no se extrapola.
4. **AUD:** letras 3M/6M oficiales + 2Y/10Y de `AUD_NOWCAST.csv` (P-8). El nominal AUD sigue en P-8.
5. El dato oficial sustituye a la estimación en cuanto existe. Horizonte máximo: 15 sesiones.

## Error medido fuera de muestra
Repetido como si se estuviera en cada fecha, de jul-2025 a dic-2026, ocultando el futuro. Error típico en pb; entre
paréntesis, el de repetir el último dato.

| | 1 sesión | 3 | 5 | 9 |
|---|---|---|---|---|
| GBP nominal 10Y | 3,4 (5,5) | 4,7 (8,5) | 5,5 (10,6) | 7,3 (14,0) |
| GBP TP | 2,8 (4,0) | 3,9 (5,7) | 4,6 (7,3) | 5,7 (9,5) |
| GBP RNY | 2,7 (3,7) | 3,9 (6,2) | 4,8 (8,0) | 6,8 (11,2) |
| GBP breakeven | 2,7 (3,2) | 3,9 (5,0) | 5,0 (6,6) | 7,0 (9,5) |
| AUD TP | 2,2 (3,4) | 3,0 (5,0) | 3,6 (5,8) | — |
| AUD RNY | 1,5 (2,1) | 2,2 (3,2) | 2,5 (3,5) | — |

- Solo el 6M ausente: TP 1,5 pb (7,2) y RNY 1,2 pb (8,1).
- El error declarado en pantalla cubrió la diferencia real entre el 65 % y el 87 % de las veces (lo esperado para 1σ es 68 %).
- Límites: GBP n = 202-217 bases, solapadas entre sí; AUD n = 75. Los valores de los insumos son los hoy publicados, no
  los de primera publicación. En AUD el mapa ACM es el del fichero vigente.

## Ficheros y vigilancia
- `data/est/EST_TAIL_GBP.csv`, `data/est/EST_TAIL_AUD.csv` (historial que solo crece) y `data/est/EST_TAILS.json`.
- Carpeta propia, como `data/s01b/`: no se añade regla a `sources/freshness_*.csv` ni al registro de 129 feeds, porque sus
  huellas están bloqueadas por tests y cambiarlas pide una orden aparte. La frescura se vigila en la página (§05, 3 días).
- Se recalcula en el job diario (antes del BIS) y tras cada pasada intradía de feeds oficiales.

## Dónde se ve
- §01: números de GBP (nominal, real, breakeven, TP, RNY) y AUD (TP, RNY) con «EST ±x bp» en ámbar. Los diferenciales frente
  a USD siguen con dato oficial.
- §01-b: fila «GBP EST» / «AUD EST» debajo de la oficial, solo con lo que el dato oficial no puede dar.

## Lo que NO cambia
`s01b.py`, `acm_g8.py`, `dashboard_alerts.py`, `argos_rates.py` y `sources/nowcast_aud.json` no se tocan y no leen estos
ficheros. El Brief sigue con dato oficial y su fecha.

## Pruebas
`tests/test_lote2_est_tails.py`.
