# Acta t656u/t657u · VOTE_DIR=0 → ALWAYS_NA y data/filters_size.csv

## Orden t657u (literal)

RESPUESTA A ENZO · t655u y t656u · 13-dic-2026

Gracias por parar donde había que parar. Va primero lo que falta de t655u y después t656u. Un solo informe al final con los dos.

t655u · lo que falta

1 · Tests de las reglas NZD_CASH_ON y CHF: OK, con condiciones.

- Solo puedes cambiar los tests que listaste: test_t336u_chf_month_end_control.py:45, test_t334u_freshness_new_rows.py:13 y :17, test_t360u_verified_sparse_source_clock.py:30–33 y, si de verdad hace falta, test_t352u_unknown_overdue.py:38–45 y 82–90.
- Cada cambio lleva el comentario «t655u (OWNER 13-dic-2026): reglas NZD_CASH_ON y CHF_CURVE_METH_BREAK».
- Lo que cambia en esos tests tiene que ser solo lo que codifica la regla vieja: el modelo none de NZ_CASH, CHF_CURVE_METH_BREAK como serie con fecha y sus hashes. Los hashes de t334u solo pueden moverse por las funciones de frescura de estas dos series. Compruébalo con los hashes por función, como en #179.
- Si aparece cualquier otro test roto, para y dímelo.
- En el informe: el diff de cada test, antes y después. Con la suite completa en verde, fusiona.

2 · Procedimiento de g8-admin: no necesitas alias, IP ni la ruta de la clave.

- Escríbelo empezando así: «Paso 0: entra al VPS como siempre, con el usuario sadmin y tu clave g8_admin con passphrase».
- A partir de ahí, los comandos dentro del VPS, en orden, para copiar y pegar, sin nada por rellenar. Al final, los comandos de comprobación:
  - blobs iguales a main;
  - systemctl list-timers con g8-ingest-watch diario;
  - el vigilante activo;
  - y que el próximo enzo-ops deploy normal no vuelva a bloquearse por Check B.
- Incluye en ese mismo despliegue lo de #103.
- Añade también un lanzamiento de g8-ingest-watch, para que el health.json se regenere sin esperar al lunes.
- Al lado de cada comando, una línea que diga qué hace.

3 · #181: la desviación no vale.

- El aviso tenía que saltar justo en el caso de esta semana: una decisión verificada que ya es efectiva y la serie oficial que no la refleja.
- Si policy_decisions.csv solo se llena a partir de la serie oficial, el aviso nunca saltaría en ese caso.
- Haz una PR pequeña para que el aviso compare también con policy_evidence.json o con el calendario verificado.
- Incluye un test que reproduzca el caso real: decisión del RBNZ efectiva el 10-12 y la serie a 2,75 durante 3 días. El test tiene que dar aviso.
- Comprueba también el smoke de main después de #181, que no lo comprobaste.

4 · NZD de esta tarde (19:30 WAT).

- En el informe dime si el 10-12 y el 11-12 quedaron a 3,00 PROXY y si apareció NZD_OCR_RBNZ.csv.
- Si el B2 dio 403: ¿corrió el recálculo de las PROXY igualmente? Si no corre sin el B2, eso es un fallo de #180. Ábrelo como PR con su test, porque el 403 es lo normal ahora mismo.

t656u · votes.csv · cambio de plan

Lo que encontraste cambia la tarea: XCCY y POS ya están en ALWAYS_NA y solo vota FFVA. Así que:

1 · Votes: FFVA deja de votar, sin tocar el esquema.

- Regla genérica en _vote: si el último correo del módulo trae VOTE_DIR=0, el módulo se trata como ALWAYS_NA. No lo dejes como una excepción a mano solo para FFVA.
- Se aplica desde la fecha de fusión en adelante. Las 2465 filas ya publicadas no se reescriben: quedan como histórico.
- COLUMNS, inputs_hash y el validador no cambian.
- Tests:
  - uno nuevo con un correo VOTE_DIR=0 que no mueve el recuento;
  - otro que compruebe que las filas históricas de FFVA no cambian.
- Si algún test existente fija que FFVA vota +1/−1 en fechas futuras, puedes cambiar solo esa aserción, con el comentario «t656u (OWNER 13-dic-2026): FFVA pasa a filtro, VOTE_DIR=0». Cualquier otro test que rompa: para y dímelo.

2 · Tamaños: fichero aparte, no en votes.csv.

- Fichero nuevo filters_size.csv, con su propio validador y sus tests. No entra en inputs_hash de votes.csv.
- Una fila por fecha, módulo y divisa (o par). Columnas:
  - date, module, script_version, ccy_or_pair;
  - size_buy y size_sell (POS y FFVA, de SIZE_BY_CCY y PAIR_SIZE_*);
  - gate_state (XCCY: OK / REDUCE / CUT);
  - blind (el «?» de NA/STALE);
  - mail_received_at.
- Lo lee el mismo ingest de los correos. No cambia nada de votes.csv.

3 · Consumidores.

- Lista quién lee votes.csv (dashboards, JSON de los bots, otros scripts) y si alguno depende del voto de FFVA.
- No los cambies: solo la lista.

Abre la PR. Con la suite completa en verde, fusiona. En el informe:

- el diff de _vote;
- las primeras filas de filters_size.csv con los correos del 11-12;
- el votes.csv del último día con main y con la PR.

Orden

1. #181: el arreglo del aviso y el smoke.
2. Los tests de NZD_CASH_ON y CHF, y su merge.
3. t656u.
4. Procedimiento de g8-admin para Sander.
5. Lo de NZD de las 19:30.

Un solo informe al final, con los contadores totales.


## Orden t656u original (literal)

TAREA PARA ENZO · t656u · 13-dic-2026

Contexto

Desde el 9-dic-2026, tres scripts de TradingView han pasado de votar dirección a ser filtros de tamaño:

- 2-XCCY v2.9.0 SHADOW (FUNDING GATE)
- 0-POS-G8 v1.2.7 SHADOW (SIZE FILTER)
- 9-FFVA-G8 v1.6.1 SHADOW (SIZE FILTER)

Sus correos de alerta traen ya ROLE=FILTER y VOTE_DIR=0. Hoy votes.csv todavía cuenta el REGIME de FFVA (y puede que algo de POS o XCCY) como voto de dirección. Eso hay que quitarlo.

Qué tienes que hacer

1. Localiza dónde se genera votes.csv (repo, script y función) y qué campos de cada módulo suma como voto. Lista todo lo que hoy cuenta como voto de XCCY, POS y FFVA.
2. Abre una PR (sin fusionar) con esta regla:
   - Un módulo cuyo último correo trae ROLE=FILTER o VOTE_DIR=0 no suma ni resta en el recuento de dirección. Su REGIME, STATE o equivalente deja de ser voto.
   - Sus campos de tamaño se guardan como columnas aparte, sin votar: PAIR_SIZE_LONG, PAIR_SIZE_SHORT y SIZE_BY_CCY de POS y FFVA, y el estado del FUNDING GATE de XCCY (OK / REDUCE / CUT).
   - Si el correo no trae ROLE (versiones antiguas), el módulo sigue como estaba y lo marcas en el informe.
   - No cambies el voto de ningún otro módulo.
3. Tests: añade un test nuevo que compruebe que un correo con VOTE_DIR=0 no mueve el recuento. No modifiques tests existentes. Si alguno falla por este cambio, para y dime cuál y por qué.
4. Comprobación con datos reales: genera votes.csv del último día con datos con el código de main y con el de la PR, y pon los dos en el informe. Tienen que diferir solo en los votos de XCCY, POS y FFVA y en las columnas nuevas de tamaño.

Lo que no puedes hacer

- No fusiones ni despliegues nada sin mi OK.
- No toques los scripts de TradingView ni sus alertas.
- No cambies cómo votan los demás módulos.

Qué quiero en el informe

- Ruta exacta del código que genera votes.csv y la lista de lo que contaba como voto antes del cambio.
- Enlace a la PR, el diff de la función del recuento y el resultado del smoke y del test nuevo.
- Las dos versiones de votes.csv del último día (main y PR), con las filas que cambian marcadas.
- Los contadores de siempre al final.


## Cambio

- scripts/votes_ingest.py, _vote: regla genérica _is_filter_mail(kv). Si el correo trae VOTE_DIR=0, el módulo se trata como ALWAYS_NA: voto NA, no suma ni resta. No es una excepción para FFVA.
- votes.csv es append-only, así que las filas ya publicadas no se reescriben y quedan como histórico.
- COLUMNS, inputs_hash y el validador de votes.csv no cambian.
- Fichero nuevo data/filters_size.csv (scripts/filters_size.py), con su propio validador y append-only. Lo escribe el mismo ingest de correos, después de votes.csv. Si falla, no bloquea votes.csv.
- votes_ingest.yml hace git add data/filters_size.csv si el fichero existe.

## Lo que contaba como voto antes del cambio

- FFVA_G8: `<CCY>_REGIME` → ACCUM/SC +1, DIST/LIQ −1, FLAT_OI 0; NA si hay stale, proxy, ROLL=YES o STALE.
- XCCY_G8 y POS_G8: ya estaban en ALWAYS_NA (siempre NA).

## Hallazgo del 11-12

Llegan dos instancias de FFVA:

- 1.6.1, con ROLE=FILTER y VOTE_DIR=0;
- 1.6.0, sin ROLE ni VOTE_DIR, con SENT_MS 63 ms posterior.

votes_ingest toma la 1.6.0, que es la última. Con esta regla, la 1.6.0 sin ROLE sigue como estaba: podría volver a votar en un día fresco. Esto queda marcado para Sander; es su alerta de TradingView.

## Consumidores de votes.csv

- votes_ingest.py, que escribe también data/votes_weekly.json.
- scripts/tools/votes_csv_validate.py y votes_csv_merge.py (driver de merge append-only).
- scripts/tools/private_data.py.
- g8-macro-data: infra/vps/bin/compare_shadow.py (solo lectura del repo público) y watch_prod.py (vigila el workflow).
- g8-macro-data tools/gates/gate_ind.py: tiene una referencia «PART: voto FFVA», pero prohíbe abrir el votes.csv real.

No se cambia ninguno.
