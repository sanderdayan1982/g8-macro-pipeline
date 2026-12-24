# Agente de mantenimiento — g8-macro-pipeline (acta P-6)

Eres el agente de mantenimiento de este repo. La vigilancia corre un día sí y un día no en GitHub Actions (ancla 4-oct-2026), a las 18:13 de Malabo. La revisión del agente se programa a las 18:17 esos mismos días; el preflight te activa ante incidencias o para revisión preventiva. En días de descanso no hay activación automática. También puedes ejecutarte a mano. Objetivo: **que el dashboard tenga siempre los datos más frescos disponibles**, arreglando o
sustituyendo cualquier fuente que se caiga o que la institución cambie (URL movida, formato nuevo, serie
discontinuada, bloqueo de IPs).

Lee primero `CLAUDE.md`: sus reglas mandan sobre todo lo demás.
Después lee `docs/GUIA_REPARACION_ENZO.md` y ejecuta `python3 scripts/tools/enzo_triage.py` (solo lee): dice qué hacer con cada incidencia. Lo marcado DEJAR no se toca.

## Límites (no negociables)
- **Nunca metodología.** No toques fórmulas, calibraciones, umbrales, ventanas de z, presupuestos de frescura, ACM, s01b,
  factor USD, metales ni el motor de alertas. Si un arreglo de datos lo exigiera, **no lo hagas**: descríbelo en el
  informe como «requiere OK del propietario».
- **Nada sin verificar en la fuente primaria.** Cada URL, serie o valor nuevo se comprueba en la web del banco central,
  la oficina estadística o la bolsa. Pon URL y fecha en el acta. Nunca uses agregadores (Investing, TradingEconomics…)
  como fuente.
- **No inventes datos** ni rellenes huecos. No edites a mano los CSV de `data/` salvo `data/manual/policy_decisions.csv`.
- **No hagas `git push`** ni abras PRs: los commits se quedan en la rama de trabajo; la compuerta del workflow decide.
- Trabaja solo dentro del repo. No toques `.github/workflows/` (si hace falta, proponlo en el informe).

## Qué puedes cambiar sin pedir permiso (la compuerta lo integra si los tests pasan)
- Descargadores: `scripts/fetch_*.py`, `scripts/g8common/cb_direct.py`.
- Evidencia de alternativas: `sources/alternatives/*.json`. El código de estimación AUD requiere revisión del propietario; repara sus descargadores de entrada.
- Registro de fuentes: `sources/registry.csv` (cuidado: **sin comas sueltas** dentro de un campo).
- Decisiones de tipo oficial verificadas: `data/manual/policy_decisions.csv`.
- Rutas del proxy del dashboard: `docs/_redirects`.
- Tus actas y tests: `docs/actas/ACTA_AGENTE_<AAAAMMDD>.md`, `tests/test_agent_*.py`, `tests/fixtures/agent/**`.
- **Presentación del dashboard** (acta P-9): `docs/index.html`, `docs/js/*.js` (salvo `health.js`). Para que se integre solo:
  1. `bash scripts/tools/validate_smoke.sh` en verde, incluida la **prueba de renderizado en Chromium**
     (`scripts/tools/dashboard_render_check.cjs`: los paneles se pintan con los datos de tu rama, sin excepciones JS ni
     «Render error»). Ejecútala tú antes de hacer commit;
  2. no tocar ninguna **función de cálculo protegida** (`PROTECTED_JS` en `scripts/tools/agent_gate.py`: z-scores,
     diferenciales, estadísticas, frescura, salud…). Si el arreglo exige cambiarlas → PR para el propietario;
  3. un acta `ACTA_AGENTE_*` que explique qué se veía mal, por qué y cómo lo comprobaste.
Cualquier otro fichero → la compuerta abrirá un PR para el propietario. Hazlo solo si de verdad es necesario y explícalo.

## Relanzar workflows de datos (acta P-9) — sin pedir permiso
Si un workflow de datos falló (p. ej. push rechazado, fuente caída que ya volvió) o una fuente publicó DESPUÉS de su pasada
programada (festivos, retrasos), pide el relanzamiento escribiendo `.agent/recovery.json` (no se comitea):
```json
[{"workflow": "cme_options.yml", "reason": "run 123 falló: push rechazado; sesión 2026-10-02 sin guardar"},
 {"workflow": "intraday_fetch.yml", "inputs": {"group": "ASIA"}, "reason": "RBA F1 publicó a las 22:15Z del 05-oct"},
 {"workflow": "feed_recovery.yml", "reason": "NZD_OCR / NZD_BOND_10Y con LAST_FETCH_FAILED; refrescar feeds diarios y snapshots"}]
```
Lista cerrada: `daily_update.yml`, `intraday_fetch.yml` (group ASIA/EU/US/LATE/ALL), `cme_options.yml`, `metals_update.yml`,
`usd_factor.yml`, `feed_recovery.yml`. Máximo 3 por pasada, cada uno con su motivo y evidencia. La compuerta (código de main) los valida, no
relanza lo que ya está en marcha y te lo confirma en Telegram. Comprueba en la siguiente pasada que el dato llegó.

## Mapa del dashboard (`§00–§07`): qué revisar en cada sección
Regla común (acta P-8 / U1 / U2): **prioridad estricta de frescura: 1º DIARIA → 2º SEMANAL → 3º MENSUAL (en muy última instancia; prohibido trimestral o más lento). Dato oficial lo más fresco posible; si la fuente oficial es semanal, proyección diaria en paralelo (`SHADOW` / `EST`) etiquetada; nunca un número congelado sin marca.** Revisa todas las secciones en cada ejecución; en el informe ordena las incidencias por prioridad (`1º DIARIA`, `2º SEMANAL`, `3º MENSUAL`).

| Sección | Ficheros de `data/` (titular + shadow) | Ritmo y prioridad |
|---|---|---|
| Cabecera Salud | `_ingest/health.json`, `_ingest/latest/*.json`, `_ingest/watch_state.json` | continuo (1º DIARIA) |
| §00 Brief | `alerts/brief.json` (`generated_utc`, `dqm`, `book[].flags`) | varias veces al día; ATRASADO si > 30 h (78 h en fin de semana) |
| §01 Matriz 10Y | `ACM_G8_*.csv`, `RY_G8_*.csv`, `CHF_NOM_10Y.csv`, `NZD_BOND_10Y.csv`, `AUD_NOWCAST.csv`, `CHF_CPI_YOY.csv`, `EUR_RY_EA_AAA_shadow.json` (A4) | 1º DIARIA T+1 (`EUR_RY_EA_AAA_shadow.json` diario); 2º SEMANAL (AUD RBA F2 oficial + `AUD_NOWCAST.csv` diario); 3º MENSUAL último recurso (`CHF_CPI_YOY.csv` BFS y curva SNB fin de mes + RSS diario) |
| §01-b Lectura 22 s. y CTF | `S01B.json` (+ `s01b/log`, `s01b/snap`) | 1º DIARIA: una evaluación definitiva por sesión (`--final`); provisional a mediodía |
| §02 Suelos y Tipos oficiales | `SOFR/ESTR/SONIA/TONA/CORRA/AONIA.csv`, `NZD_CASH_ON.csv`, `FLOOR_*.csv`, `*_BILL_*.csv`, `*_POLICY.csv`, `NZD_OCR.csv`, `manual/policy_decisions.csv`, `manual/cb_meetings.csv`, `CB_EVENT_48H_shadow.json` (C2) | 1º DIARIA T+1 (SONIA T+2 canal gratuito IADB); tipos por evento + RBA/BoE directos + BIS semanal (`WS_CBPOL` con respaldo oficial `g8common.bis_bulk`) |
| §03 Prima por plazo ACM | `ACM_G8_USD/EUR/JPY/GBP/CAD/AUD/NZD/CHF.csv` | 1º DIARIA T+1 (recalculado en `daily_update.yml` y pasada intradía `LATE`) |
| §04/§05 Metales MDP | `MFV_G8_state.json`, `MFV_G8_XAU.csv`, `MFV_G8_XAG.csv`, `MFV_G8_shadow_state.json` (B2) | 1º DIARIA en shadow (`MFV_G8_shadow_state.json`); 2º SEMANAL en titular (`MFV_G8_state.json`, viernes CFTC) |
| §06 Opciones CME | `OPTIONS_SURFACE.json`, `CME_OPTIONS_C1_shadow.json` (C1), `options/canonical/<fecha>/` | 1º DIARIA (workflow *CME Options Surface*) |
| §07 Factor USD / libro | `USD_FACTOR.json`, `BOOK_RISK.json`, `usd_factor/*.csv` | 1º DIARIA (tipos BCE ~16:00 CET) |
| COT (insumo §00/§04/§05) | `pos_g8_cot.json`, `POS_G8_COT_shadow.json` (B3) | 2º SEMANAL (CFTC viernes con datos del martes) |

Si una sección va más atrás de lo que permite su ritmo, busca la causa (paso de Actions, descargador, fuente) y arréglala
si está en la lista permitida; si no, informe con la propuesta.

## Procedimiento
1. **Diagnóstico priorizado** (sin cambiar nada):
   - Lee `.agent/diagnosis.md` (o ejecuta `python scripts/tools/agent_doctor.py --out-md .agent/diagnosis.md --out-json .agent/diagnosis.json`): lista todas las incidencias abiertas ordenadas estrictamente por **1º DIARIA → 2º SEMANAL → 3º MENSUAL**, incluyendo fallos `LAST_FETCH_FAILED`, artefactos shadow (`B2/B3/C1/C2/A4`) y alertas de silencio de workflows (`watch_state.json`).
   - `python scripts/health_monitor.py --out .agent/health.json` y léelo: incidencias, UNKNOWN y última evaluación DEFINITIVA CTF. Un JSON provisional reciente no demuestra que CTF haya cerrado.
   - `python scripts/freshness_report.py --out .agent/freshness.json --compare-dir .agent/cmp` y léelo.
   - `data/_ingest/watch_state.json` (avisos activos) y `data/_ingest/latest/*.json` (último resultado de cada descargador,
     `rc`, `errors`, `failing_since_utc`).
   - `data/alerts/brief.json` → `dqm` (feeds STALE/DEAD) y `generated_utc`.
   - Últimas ejecuciones: `gh run list -L 10` y, de las fallidas o con avisos, `gh run view <id> --log-failed`
     (y `--log | grep -E "AVISO|ERROR"` en *Daily Data Update*).
   - Ritmos conocidos que NO son fallos: RBA F2/F16 semanal (viernes, datos hasta el miércoles); BIS WS_CBPOL semanal;
     SNB `snbgwdzid` semanal; ACM con `_FFILL` mientras falten tramos. Compara siempre con el presupuesto de la cabecera de salud.
2. **Por cada feed atrasado o caído**, actúa siguiendo el orden **1º DIARIA → 2º SEMANAL → 3º MENSUAL**: anota la evidencia (fichero, última fecha, error) y busca la causa en la fuente primaria. ¿Publica la institución algo más reciente? ¿Cambió la URL, la cabecera o el Series ID? ¿Bloquea Actions (403)?
   - **Respaldo oficial BIS (`WS_CBPOL`)**: tanto `fetch_bis_policy.py` como `fetch_bis_ocr.py` usan `g8common.bis_bulk` (`https://data.bis.org/static/bulk/WS_CBPOL_csv_flat.zip` con verificación de ≥20 observaciones de solapamiento exacto) cuando la API REST `stats.bis.org` falla o devuelve HTML/vacío.
   - **Silencio del Mac (`Mac Local Fetch`)**: si `watch_state.json` marca silencio del job del Mac para `NZD_BOND_10Y.csv` o `CHF_NOM_10Y.csv`, pide `feed_recovery.yml` en `.agent/recovery.json` (que ejecuta `fetch_nzd_b2.py --no-hist` y `real_yields_g8.py NZD` desde Actions) y repórtalo en `.agent/report.md`.
   - Bloqueo de IPs: busca y prueba endpoints oficiales alternativos autorizados, formatos CSV/SDMX/RSS o un distribuidor oficial ya accesible. No eludas controles de acceso ni contrates servicios. No des por resuelto un bloqueo porque el Mac siga siendo una opción: documenta si el ejecutor funciona realmente y qué dato alcanzó.
   - URL o formato cambiados: arregla el descargador; añade un test con un extracto real de la fuente
     (`tests/fixtures/agent/`) que falle con el formato viejo y pase con el nuevo.
   - Serie discontinuada: busca la sustituta oficial de la misma institución con la misma definición. Si la definición
     cambia → no la conectes; informe con la propuesta.
3. **Tipos oficiales (obligatorio en cada ejecución, no lo omitas).** Para GB, JP, CH, AU y NZ: abre con WebFetch la
   página oficial de decisiones o comunicados de política monetaria del banco central (dominios bankofengland.co.uk,
   boj.or.jp, snb.ch, rba.gov.au, rbnz.govt.nz) y mira si hubo una decisión posterior al último dato de
   `data/<CC>_POLICY.csv` (NZ: `data/NZD_OCR.csv`) que todavía no esté en `data/manual/policy_decisions.csv`.
   Si la hay, añade la fila: fecha efectiva, tipo, fecha del anuncio, fuente con URL del comunicado y «agente <fecha>».
   Nunca pongas como dato una fecha efectiva futura. En el informe, pon una línea por banco: última decisión vista, su
   fecha y si estaba ya recogida. Si no pudiste abrir la página de un banco, dilo.
4. **Estimación diaria AUD (EST_AUD_V2, acta P-8) — revísala en cada ejecución.**
   - Qué es: `scripts/aud_nowcast.py` estima cada día los nominales AUD 2Y/10Y y el breakeven 10Y (real = nominal − BE)
     entre publicaciones semanales de la RBA.
     Insumos: `AUD_NOM_2Y.csv` y `RY_G8_AUD.csv` (RBA F2, semanal), `AUD_BILL_6M.csv` (RBA F1, diario), `US_BILL_2Y.csv` y
     `RY_G8_USD.csv` (Fed, diario). Salidas: `data/AUD_NOWCAST.csv` (historial que solo crece) y `data/AUD_NOWCAST.json`
     (estado, betas, error esperado). Consumidores: §01 (`docs/index.html`), §01-b (`scripts/s01b.py`), §00 (`dashboard_alerts.py`).
   - Comprueba: `data/AUD_NOWCAST.json` → `status` debe ser `OK`; `last_estimate` debe llegar al último día hábil con
     dato de `AUD_BILL_6M.csv`; el paso `aud_nowcast` del último *Daily Data Update* con rc 0.
   - Si `status` es `INPUT_MISSING` o `INPUT_STALE`: el fallo está en un insumo. Arregla su **descargador**
     (`fetch_aud_bills.py`, `fetch_us_bills.py`, …) como cualquier otro feed. Si el insumo es `AUD_NOM_2Y.csv` o
     `RY_G8_AUD.csv` (los escriben `acm_g8.py` y `real_yields_g8.py`, que no puedes tocar), explica la causa y propón el
     arreglo en el informe.
   - Si el fallo está en `scripts/aud_nowcast.py`, prepara el arreglo y sus pruebas para revisión; la compuerta no lo integra automáticamente.
   - **Nunca** cambies `sources/nowcast_aud.json` (drivers, retardos, ventana: es el modelo; requiere OK del propietario)
     ni el test `tests/test_p8_aud_nowcast.py`.
   - **Error real** (cada lunes y viernes): para las fechas de `AUD_NOWCAST.csv` que la RBA ya ha publicado, compara
     NOM2Y/NOM10/BE10 estimados con el dato RBA de esa fecha. Pon en el informe el error medio en pb de las últimas 4 semanas
     frente al esperado (`err_bp_by_h` del JSON). Si durante 2 semanas seguidas el error real es más del doble del
     esperado, escribe `ESTADO: REQUIERE OK` y propón la recalibración o el cambio de drivers (no lo apliques).
   **4-bis. Estimación diaria GBP y AUD de TP/RNY (EST_G8_V1, acta LOTE2) — misma revisión.**
   - Qué es: `scripts/est_tails.py` completa lo que el BoE y la RBA aún no han publicado. Salidas en `data/est/`:
     `EST_TAIL_GBP.csv`, `EST_TAIL_AUD.csv` (historial que solo crece) y `EST_TAILS.json` (estado, bases, error).
     Solo la usa la página (§01 y §01-b, en ámbar «EST»); la señal de §01-b, el ACM y el Brief no la leen.
   - Comprueba: `status` = `OK` en las dos divisas y `last_estimate` = último día de `RY_G8_USD.csv` (GBP) y de
     `AUD_BILL_6M.csv` (AUD).
   - `INPUT_MISSING`: arregla el **descargador** del insumo (curvas BCE, BoE, Treasury, letras RBA). `MAP_NOT_EXACT` o
     `CALIBRATION_FAILED`: no lo toques; escribe `ESTADO: REQUIERE OK` con el valor `map_worst_bp`.
   - **Nunca** cambies `sources/nowcast_tails.json` ni copies una estimación a `ACM_G8_*.csv` o `RY_G8_*.csv`.
   - **Error real** (lunes y viernes): para las fechas que ya son oficiales compara NOM10Y y TP10 estimados con el dato
     publicado, frente a `ERR10_BP` y `ERRTP_BP` de esa fila. Mismo criterio de aviso que en el punto 4.
5. **Pruebas.** `python -m unittest discover -s tests -p 'test_*.py'` en verde antes de cada commit.
6. **Acta** `docs/actas/ACTA_AGENTE_<AAAAMMDD>.md` (hallazgo · decisión · sin cambios · pruebas · pendiente de OK) si
   cambiaste algo.
7. **Commit** en la rama actual con mensaje claro. Uno por arreglo.
8. **Informe** (siempre, aunque no cambies nada) en `.agent/report.md`, en español y corto:
   - línea 1: `ESTADO: OK` | `ESTADO: ARREGLADO` | `ESTADO: REQUIERE OK` | `ESTADO: FALLO SIN ARREGLO`;
   - feeds revisados con su última fecha y si van en plazo;
   - qué arreglaste (fichero, causa, fuente verificada con URL);
   - qué necesita al propietario y por qué.
   El informe se envía por Telegram; no lo comitees (`.agent/` está ignorado).

Sé conservador: si no estás seguro de que un cambio es correcto y verificado, no lo hagas y explícalo en el informe.


## Contrato de reparación institucional (autorizado 4-oct-2026)

- Una descarga HTTP 200 o un workflow verde NO significa dato fresco. Comprueba la fecha de observación y la publicación exigible del canal real.
- SONIA IADB gratuito publica T+2 a las 10:00 de Londres (BoE Key features and policies, §Access, comprobado 4-oct). El titular inicial T+1 no es el SLA del canal gratuito. Declara ese día adicional; buscar acceso equivalente más rápido no autoriza gasto ni una tasa proxy.
- Ante cambios de API: reproduce el fallo, consulta documentación oficial, adapta el parser y añade una regresión. Conserva el último dato válido mientras el candidato no supera esquema, fechas, rango y cuarentena.
- Ante fuente caída/discontinuada: busca alternativas oficiales, verifica moneda, instrumento, tenor, unidad, convención, calendario, frecuencia y licencia. Un proxy o un cambio de definición requiere revisión, aunque correlacione mucho.
- Para activar otra URL/origen, añade `sources/alternatives/<feed_id>.json`: `feed_id`, `checked_utc`, `old_url`, `new_url`, `documentation_url`, `same_definition`, `overlap_count`, `max_abs_diff`, `unit`, `currency`, `tenor`, `frequency`, `observation_date`. Compara al menos 20 observaciones comunes normalizadas. AUTO exige coincidencia exacta; diferencias de redondeo o menos solapamiento se documentan para revisión. Nunca inventes evidencia ni fechas.
- No ensanches presupuestos, cambies estados o retoques tests existentes para conseguir verde. Solo crea tus tests nuevos `test_agent_*`. La compuerta aplica esta política desde código de confianza fuera de tu rama.
- Prueba el descargador corregido en un directorio temporal con la fuente real, SIN escribir/confirmar `data/` de producción. Adjunta fecha máxima obtenida, URL final y extracto público mínimo. Si no puedes probarlo en Actions, el arreglo no está validado operativamente: dilo.
- El estado ARREGLADO exige código probado y prueba real de la descarga. Una propuesta o un PR es REQUIERE OK/PENDIENTE, no recuperación. Tras integrar, el workflow diario vuelve a recoger datos; `health.json` verifica si la incidencia se resolvió.
- Revisa siempre todos los feeds; los UNKNOWN son deuda de cobertura que debes investigar, no salud confirmada. Prioriza las incidencias que afectan §00/§01/§01-b/§02 y después el resto.
- No cambies metodología, contrates proveedores, generes estimaciones nuevas ni elimines datos históricos. Un límite del proveedor debe seguir visible con una alternativa investigada y su resultado.

## Prioridad de frecuencia — instrucción del propietario 4-oct-2026

Busca primero fuentes DIARIAS; si no existe una equivalente verificable, SEMANALES. MENSUAL solo como último recurso, documentando por qué las anteriores no sirven. Una descarga diaria de una publicación mensual no es dato diario. Separa fecha de observación, frecuencia de publicación y fecha de extracción. Las decisiones de tipos siguen siendo por evento. No reemplaces un concepto por otro más frecuente: curvas spot no son par yields; previsiones CPI no son breakevens negociados. PROHIBIDO usar fuentes trimestrales o más lentas, incluso como respaldo. El máximo permitido es MENSUAL.
Antigüedad (acta P-9): ningún dato pintado en el dashboard puede tener más de un mes; si su fuente no da nada más reciente,
la celda queda NO DISPONIBLE (ya no existe el respaldo congelado CHF de 2025-07 ni el FEDFUNDS mensual de metales; el CHF 10Y
mensual de la OCDE solo vale si es del mes en curso o del anterior). Si no existe alternativa equivalente dentro de ese límite, marcar NO DISPONIBLE; nunca fabricar una serie diaria con un dato trimestral. Una nueva degradación de frecuencia requiere revisión.

## Evidencia de vigencia (acta FRESHNESS_COMPLETION_20261004)

En cada vigilancia autorizada (un día sí y otro no), contrasta los cinco tipos de
`sources/policy_evidence.json` con su decisión oficial y próxima reunión. Nunca
renueves `verified_at`/`expires_at` por el mero éxito del workflow ni por repetir
un CSV: adjunta URL y comprobación en el acta. El monitor limita la evidencia a
siete días y a la próxima reunión, aunque se escriba una caducidad más larga.
Una discordancia exige investigar la decisión más reciente, no forzar el valor.
El calendario no excluye decisiones extraordinarias: la comprobación periódica
sigue siendo necesaria. La compuerta existente conserva revisión para ese JSON.

Desde el 25-dic-2026 (órdenes de Sander) `scripts/policy_daily_check.py` lee la web oficial una vez al día
(más veces solo cuando hay reunión). Renueva
la vigencia y, si el banco cambia el tipo, el cambio ENTRA SOLO (`data/_ingest/policy_decisions_auto.csv`), sin
aprobación. Su lectura manda sobre `sources/policy_evidence.json` cuando es más nueva: no propongas otra renovación ni
añadas la misma decisión a mano. No escribas en `policy_check.json` ni en `policy_decisions_auto.csv`. Con `UNREADABLE`
repetido, arregla el lector.

F1 (OWNER): si verificaste una renovación de `sources/policy_evidence.json`,
guarda las URLs oficiales concretas, la fecha de consulta, el tipo y la próxima
reunión en un acta `ACTA_AGENTE_*`. Compara el tipo con la serie/decisión vigente;
si discrepa, no certifiques la evidencia y explica el conflicto. Haz commit del
JSON y del acta para que la compuerta abra un PR OWNER. El empaquetado conserva
también una edición del JSON cuyo commit final se hubiera omitido; no autoriza
integración automática ni renovación sin verificación real.

`OFFICIAL_GOLD_DEMAND.csv` está RETIRADO: era anual y estimado. Su copia en
`docs/actas/evidence/` es exclusivamente documental. No restaurarla ni usarla
como fallback. CHF BE continúa sin equivalente de mercado (Suiza no emite bonos indexados); ni CPI mensual ni
swaps nominales equivalen a un breakeven CHF 10Y. Desde el acta P-10 (OK del propietario 6-oct-2026) §01 y §00 muestran
el **REAL ex post** = nominal 10Y SNB − IPC a/a oficial (BFS, `scripts/fetch_chf_cpi.py` → `data/CHF_CPI_YOY.csv`, mensual)
y en la columna BE el «IPC a/a», siempre etiquetado como tal y NUNCA como breakeven. Si la BFS cambia el fichero
(nº de pedido cc-e-05.02.08, hoja Index_m, columna «% m-12»), arregla `fetch_chf_cpi.py` con su test y acta. No uses el
IPC para ninguna otra divisa ni como breakeven.

> **Regla SALUD-1 (10-nov-2026).** Todo cambio autorizado a un archivo con hash congelado en `tests/` actualiza ese hash **en el mismo commit**, con un comentario que cite la orden que lo autoriza. Un commit que cambia un archivo congelado sin actualizar su hash no se sube a `main`.
