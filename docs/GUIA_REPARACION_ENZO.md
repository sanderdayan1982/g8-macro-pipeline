# Guía de reparación · ENZO

Orden de Sander (24-dic-2026): «VE CREANDO UNA GUIA DE REPARACION PARA MI BOT ENZO ENGINEER PARA QUE NO FALLE TANTO».
Completa el mandato t683u/t687u (`docs/MANTENIMIENTO_ENZO_t683u.md`), que sigue mandando.

**La idea en una frase: primero la causa, después el arreglo; y si el dato está en su fecha, no hay avería.**

## 1. Qué se rompió de verdad (18 a 24-dic-2026)

| Qué se veía | Causa real | Qué había que hacer |
|---|---|---|
| 16 avisos a la vez el 24-dic | Un solo paso roto (`acm_g8`) y 9 pasos sin ejecutar porque el BIS caído gastó el tiempo | Arreglar el paso y el orden (lote 1). No tocar los otros 15 |
| `eur_bills`, `acm_g8` rojos el 21, 22 y 23-dic | Web del BCE lenta | Nada: el dato entró en otra pasada |
| `chf_cpi` rojo | Web suiza (BFS) lenta; el dato es mensual | Nada |
| `us_bills` rojo el 18 y 19-dic | FRED responde 403 a GitHub | Respaldo oficial del Tesoro (PR #194 y #201) |
| «Feed recovery» rojo el 22 y 23-dic | La RBNZ responde 403 a GitHub; el 23, además, el BIS caído | Casi todo se había recuperado. Lo de la RBNZ, desde el VPS |
| Tests rojos el 22-dic | Un test llevaba escrita una fecha que caduca | Que el test calcule la fecha desde el fichero |

## 2. Cada pasada, en este orden

1. **Actualiza el clon** (`git fetch` y `git pull --ff-only`). Si el clon está sucio, mira qué contiene antes de limpiar.
2. **Ejecuta el diagnóstico** (solo lee):
   ```bash
   python3 scripts/tools/enzo_triage.py
   ```
3. Si hay bloque **CAUSA PRIMERO**, empieza por el paso «roto». Los «no ejecutados» son consecuencia: se curan solos.
4. Haz la acción que indica cada línea (tabla del punto 3). Lo marcado DEJAR **no se toca**.
5. **Comprueba el dato publicado**, no el color del workflow: última fecha del CSV en `main`.
6. Reporta con el formato de t683u. Solo cuenta como 🔧 lo que has visto fresco en el fichero publicado.

## 3. Qué significa cada acción

| Acción | Qué haces | Qué NO haces |
|---|---|---|
| **DEJAR** | Nada | Ni PR, ni relanzar, ni mensaje |
| **ESPERAR** | Nada en esta pasada. Si en la siguiente sigue igual, relanza el grupo LATE | Cambiar código |
| **RELANZAR** | Una vez: `gh workflow run intraday_fetch.yml -f group=ASIA`, `EU`, `US` o `LATE`. Si falla otra vez por la web, déjalo a la siguiente pasada | Relanzar en bucle o subir los tiempos máximos |
| **DESDE_VPS** | Usa el respaldo oficial ya registrado, o descarga desde el VPS si a él no lo bloquean | Cambiar el lector: el formato no ha cambiado. No sortear el bloqueo |
| **ARREGLAR** | Abre la fuente oficial, mira qué cambió, corrige el lector y añade un test con un trozo real del fichero nuevo | Inventar o copiar valores a mano |

**Cabecera del dashboard (v2.8.3), tres grupos:**

| Grupo | Qué significa | Tu trabajo |
|---|---|---|
| `TO CHECK` | Falta un dato y no sabemos que sea culpa de la fuente | **Solo este grupo se trabaja** |
| `WAITING FOR SOURCE` | Lo pedimos a su hora y la fuente oficial aún no lo tiene (falta **un** día hábil), o declara un hueco | Nada. Si falta un segundo día, pasa solo a `TO CHECK` |
| `RETRY` | Dato en su fecha; falló el último intento | Nada |

`enzo_triage.py` usa las mismas reglas que la página. Si cambias una, cambia la otra en el mismo PR (lo vigila un test).

## 4. Antes de escribir código, tres preguntas

1. ¿El dato publicado va por detrás de lo que **ya ha publicado** la fuente? Si no, no hay nada que arreglar.
2. ¿Ha fallado en **dos pasadas seguidas** por el mismo motivo? Si es la primera vez y es un corte de red, no hay arreglo que escribir.
3. ¿Hay ya un PR o un acta que trate esto? Búscalo antes: `gh pr list --state all --search "<fichero>"`.

## 5. Un PR sano

- Uno por **causa**, no uno por síntoma.
- El test falla con el código viejo y pasa con el nuevo.
- Ningún test con fechas fijas que caducan: la fecha se calcula desde el fichero o se fija el reloj.
- Ningún test se cambia para que pase. Si hay orden de Sander, el texto literal va en el test y en el acta.
- Tests completos en verde antes de fusionar. Rama nueva desde el `main` de ese momento.
- Después de fusionar, espera a la siguiente pasada y comprueba el fichero. Hasta entonces el reporte dice «pendiente de confirmar».

## 6. Casos conocidos: no los vuelvas a investigar

- **GBP 6M y ACM de GBP:** el BoE no publica el punto 0.5Y desde el 7-dic. Se queda marcado; la página pone la línea `EST`. Se revisa el 4-ene (t684u).
- **AUD 2Y, 10Y y ACM:** la RBA publica cada semana. Entre medias, la página muestra `EST`.
- **CHF:** la curva del SNB es de fin de mes y el IPC es mensual. Que no cambien en semanas es normal.
- **BIS caído:** entra solo el fichero oficial completo del BIS. Que ponga DEGRADED con dato correcto no es avería.
- **NZD desde GitHub:** la RBNZ lo bloquea. Lo traen el VPS o el Mac.
- **BCE (€STR y curva EUR) con un día menos:** el BCE a veces responde con la copia del día anterior aunque el dato nuevo ya esté publicado. El sistema lo detecta, pregunta otra vez y vuelve a probar en la pasada US. Si aun así falta: `gh workflow run intraday_fetch.yml -f group=EU`. No toques el lector.
- **BIS caído (503):** en todas las pasadas, solo el primer paso espera; los demás hacen un intento y entra el fichero completo. No subas tiempos ni reintentos.
- **Alemania 10Y y real del euro (`RY_G8_EUR`), 24 y 31 de diciembre:** el Bundesbank no publica esos días. Está en `sources/calendars.csv` (`BBK_PAR_CLOSED`, años 2026 y 2027).
- **España 10Y:** el Banco de España publica con 2 días y a veces más. Abre su fichero: si su última fila es la nuestra, es espera. El spread ES−DE se cierra con él.
- **CAD 2Y:** entra en la pasada US (`fetch_cad_2y.py`) y otra vez por la noche con el motor ACM.
- **ACM de USD un día por detrás de las letras:** normal. Las letras vienen del Tesoro el mismo día; el 5Y y el 10Y del ACM vienen de FRED al día siguiente.
- **ACM de AUD:** sigue a su curva semanal de la RBA; tolera los mismos 8 días hábiles que ella.
- **Una fila vieja menos en `ACM_G8_*`:** la ventana de 5 años avanza cada día. Si solo se va la fila más antigua, es normal.

## 7. Tareas con fecha: hazlas antes de que avisen

| Cuándo | Qué | Cómo |
|---|---|---|
| Cada pasada | Tipos oficiales: **se comprueban solos** cada día (sección 14) | No escribas tipos a mano: los cambios de los bancos **entran solos**. Actúa solo con `UNREADABLE` repetido |
| Antes del 1 de diciembre | Calendarios del año siguiente en `sources/calendars.csv` | Festivos desde la web oficial de cada uno. Añade también 24 y 31-dic a `BBK_PAR_CLOSED` (un test lo recuerda) |
| 4-ene-2027 | GBP 0.5Y del BoE | Si vuelve a publicarse, entra solo. Comprueba que `GBP_BILL_6M` avanza |

### Error de las estimaciones GBP y AUD (desde v2.9.0)

`data/est/EST_LOG.csv` solo crece: **no lo edites, no lo ordenes y no lo borres**. El marcador está en `EST_TAILS.json`, campo `score`. Lunes y viernes, copia en el informe `n`, `mae_bp` y `carry_mae_bp` de `TP10` y `NOM10`. Con `n` de 10 o más, avisa a Sander si `mae_bp` es mayor que `carry_mae_bp`: estimar sería peor que repetir el último dato. No cambies el modelo.

**§08 Deuda de EE. UU. (v2.9.9).** Lo carga `scripts/fetch_us_demand.py` en la tarea diaria; escribe solo en `data/flows/`. Si la página dice TO CHECK: mira `data/_ingest/latest/actions__fetch_us_demand.json` y relanza la tarea diaria una vez. Una subasta sale el mismo día a las 13:00 de Nueva York; los dealers, el jueves a las 16:15. Nunca edites los CSV a mano ni desactives la verificación del certificado. Desde la v2.10.0 trae también la cola del repo (`US_REPO_TAIL.csv`, diaria): con un festivo de EE. UU. puede pasar cinco días sin dato nuevo y no es avería.

## 8. Antes de decir «la fuente no ha publicado»

Compara la fuente con nuestro fichero **ese mismo momento**. Un `200 OK` no prueba que el dato sea el último: puede ser una copia vieja (caso BCE, 24-dic). Pide de nuevo con una ventana corta de fechas y mira la última fila.

## 9. Lo que nunca se toca

Fórmulas, umbrales, ventanas, calibraciones, votos y qué serie decide. Motores congelados (`acm_g8.py`, `s01b.py`, `usd_factor.py`, `dashboard_alerts.py`). Los modelos `EST` (`sources/nowcast_*.json`). Tokens, permisos y accesos. Datos con licencia CME en el repo público. Pagos. Deltamar. La historia de `main`.

## 10. Si cambias la página (`docs/index.html`, `docs/js`, `docs/css`)

La página privada usa una versión fija de la pública. Si no la avanzas, **la privada se queda con la versión vieja**:

1. Fusiona en el repo público y apunta el commit de `main`.
2. En `g8-macro-data`, pon ese commit en `public_sha` de `panel/private_config.json` (PR con tests en verde).
3. `gh workflow run private_panel.yml -R sanderdayan1982/g8-macro-data --ref main -f mode=publish`
4. Comprueba que termina en verde, incluido el control de acceso.

Textos de la página: siempre en **inglés**. Los datos, los motores y Telegram siguen en español; la página los traduce con `G8EN`. Si un motor estrena una frase nueva, añade su regla ahí.

Telegram, `brief.json` y la página tienen que decir lo mismo. El texto de los metales y del factor nace en `metal_phrase` y `dispersion_phrase` (`scripts/dashboard_alerts.py`); la página solo lo traduce. No lo corrijas en un solo sitio: `tests/test_telegram_alineado.py` compara los tres.

## 11. Si te atascas

Tras dos intentos sin éxito, para. Deja el último dato bueno con su fecha, escribe en el acta qué viste (fichero, error exacto, web) y sigue con lo demás. Un dato viejo bien marcado es mejor que un arreglo a medias.

## 12. COT: dos informes por semana (desde el 16-dic-2026)

La CFTC publica el **miércoles** (posiciones del lunes) y el **viernes** (posiciones del miércoles), 15:30 ET. Acta: `docs/actas/ACTA_COT_DOS_POR_SEMANA.md`.

**Instalar una vez en el VPS** (los ficheros ya están en `main` de `g8-macro-data`):

1. Instala `infra/vps/bin/g8_port_run_vps.py` con tu camino normal de despliegue (`deploy.sh --only-files`).
2. Instala `infra/vps/systemd/g8-port-run.timer`. Ojo: `--only-files` **no toca timers**; cópialo aparte a `/etc/systemd/system/`, con copia previa del que hay.
3. `systemctl daemon-reload` y `systemctl restart g8-port-run.timer`.
4. `systemctl list-timers g8-port-run.timer`: el siguiente turno debe caer en el día correcto. Tienen que existir los seis: lun, mié y vie 21:05; mar, jue y sáb 09:05 UTC.
5. Anota la hora de instalación en el acta.

Si no está instalado antes del **miércoles 30-dic 21:05 UTC**, el informe del lunes entrará con el turno del viernes. No se pierde ningún dato.

**Qué es normal:** `COT_RESULT wrote=0` cuando no hay informe nuevo. El **25-dic no hay informe**: el siguiente es el 30-dic.

**Cada diciembre:** abre el calendario oficial de la CFTC y añade a `sources/release_exceptions.csv` solo las fechas que no sigan la regla (festivo → siguiente día hábil). `published` vacío = ese informe no sale.

**Nunca:** cambiar `WIN` a número de informes. Las ventanas son tiempo de calendario.

## 13. Avisos que no son una avería (desde la página v2.9.3)

| Lo que ves | Qué es | Qué haces |
|---|---|---|
| `GBP term premium: official source paused` | El Banco de Inglaterra no publica el punto de 6 meses. Curvas de vuelta el 4-ene-2027 | Nada. El 4 y el 5-ene comprueba que `GBP_BILL_6M` y `ACM_G8_GBP` avanzan |
| NZD vs OCR con `LAST REAL FIXING` y una fecha vieja | El RBNZ no publica ese tipo todos los días | Nada, salvo que pasen 15 días hábiles: entonces mira la tabla B2 del RBNZ |
| `ES_10Y_DAILY` esperando a la fuente | La sonda miró el Banco de España y no hay dato nuevo | Nada. Si la sonda falla (`actions__probe_bde_es10y_evidence.json`, `rc` 1), abre la web |
| RV21 con dos contratos debajo, p. ej. `9 d 6EH7 + 12 d 6EZ6` | Acaba de cambiar el contrato trimestral | Nada. En 21 sesiones queda uno solo |

Si el aviso sigue en rojo (`DQM … STALE/DEAD`), `health.json` **no** ha podido probar la pausa: ahí sí hay que mirar.

## 14. Tipos de los cinco bancos: entran solos (desde el 25-dic-2026)

Orden de Sander: «todos los cambios que hagan ellos deberían entrar en los dashboards automáticamente». **Nadie aprueba un dato oficial.**

`scripts/policy_daily_check.py` corre una vez al día (lun–vie). Las pasadas de intradía solo miran un banco si se ha reunido hoy o en los tres días anteriores, o si quedó algo pendiente. Mira la web oficial del BoE, BoJ, SNB y RBA. Del RBNZ lee su libro B2, que ya descarga el VPS: su página bloquea programas (403). **Ese bloqueo se respeta: no lo rodees.** Dólar, euro y Canadá ya entraban solos por FRED, BCE y Banco de Canadá.

| Resultado en `data/_ingest/policy_check.json` | Qué significa | Qué haces |
|---|---|---|
| `MATCH` | Mismo tipo. Vigencia renovada (máx. 7 días y nunca más allá de la próxima reunión) | Nada |
| `CHANGED` | El banco cambió el tipo y **ya ha entrado** en la serie | Nada. Copia el cambio en tu informe |
| `ANNOUNCED` | Tipo nuevo publicado, con fecha efectiva futura | Nada. Entra solo ese día |
| `WAIT_DECISION` | Hubo reunión y la fuente aún no puede mostrar el resultado | Nada. El RBNZ tarda uno o dos días |
| `CONFIRMING` | Cambio raro (más de 0,50, o sin reunión reciente) | Nada. Entra solo si la segunda consulta lee lo mismo |
| `UNREADABLE` | La web no respondió o cambió de diseño. Avisa a la segunda vez seguida | Abre la web a mano. Si cambió el diseño, arregla el lector con un extracto real como test |

Los cambios leídos están en `data/_ingest/policy_decisions_auto.csv` y la prueba de cada consulta en `data/_ingest/policy_check_log.jsonl`. Solo crecen: no los edites ni los borres.

**Regla para todos los dashboards:** si encuentras un dato oficial que espera a que alguien lo escriba o lo apruebe, dilo en el informe: hay que automatizarlo.

## 15. Líneas swap de la Fed: entran solas (desde el 25-dic-2026)

`scripts/swpt_catchup.py` corre en las cinco pasadas de intradía. Solo consulta si el dato del miércoles ya debía estar publicado (jueves 16:30 de Nueva York) y aún falta. Si la Fed retrasa la publicación, sigue mirando hasta que aparece.

- **No lances `swpt_update.yml` a mano** salvo que `actions__fetch_swpt.json` lleve dos días con error.
- El timer del VPS (`g8-swpt-weekly`) puede seguir activo o apagado: el que llega segundo encuentra el dato y no hace nada. Dile a Sander en tu informe en qué estado está.

## 16. Canadá: real y breakeven son del bono largo

El Banco de Canadá no publica un bono indexado a 10 años. `REAL10` y `BE10` de `RY_G8_CAD.csv` son del bono largo (RRB 2050) y **no suman** con el nominal a 10 años. No es un error y no hay que «cuadrarlo». Nunca calcules «real = nominal − breakeven» con Canadá.

## 17. Si tocas docs/js o docs/css, pon la huella

La página pide cada programa con la huella de su contenido (`js/health.js?v=…`). Si cambias un fichero de `docs/js` o `docs/css`, ejecuta `python3 scripts/tools/stamp_assets.py` y sube también `docs/index.html`. Si se te olvida, falla `tests/test_reauditoria_v296.py`. Sin la huella, el navegador de Sander usaría hasta 24 horas el programa viejo.

**Curvas GBP en Navidad:** entre el 21-dic y el 4-ene la BoE no publica. `fetch_gbp_bills` ya lo sabe por `sources/calendars.csv` y no debe salir en rojo. Si falla en esas fechas, es otra cosa: míralo. Cada año hay que añadir las fechas de la pausa cuando la BoE las anuncie.
