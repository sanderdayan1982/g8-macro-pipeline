# Acta t657u punto 3 · el aviso NZD_OCR compara también con policy_evidence.json

## Orden literal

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


## Cambio

- cb_direct.evidence_decisions() lee sources/policy_evidence.json (entrada NZD_OCR.csv: rate + effective_on_or_before, del comunicado RBNZ y del calendario oficial de decisiones).
- cb_direct.all_verified_decisions() une policy_decisions.csv y policy_evidence.json sin duplicados.
- fetch_bis_ocr.alert_unreflected compara la serie oficial (RBNZ/BIS) con esas decisiones verificadas. El aviso salta aunque policy_decisions.csv no tenga la fila.

## Test del caso real

tests/test_t657u_nzd_alert_evidence.py: decisión RBNZ efectiva el 10-12, serie oficial a 2,75 los días 10, 11 y 14-dic, policy_decisions.csv vacío y reloj el 15-dic → 1 aviso. Cuando la serie refleja el 3,00, no hay aviso.

## Smoke de main tras #181

Run 49044525055 (sha 1d33b169f3): success.


## Orden t666u (Sander, 13-dic-2026 01:50 WAT), literal

[t666u] 13-dic-2026 01:50 WAT · verbatim
RESPUESTA A ENZO · t657u · 13-dic-2026

1 · #182: fusiona

CI en verde y cubre el caso real del RBNZ. Fusiona y comprueba el smoke de main.

2 · Los dos tests de t360u: no los cambies todavía

Fallan con UNKNOWN_OVERDUE. Con la regla nueva de NZD_CASH_ON, un feed atrasado tiene que salir LATE, no UNKNOWN_OVERDUE. Eso apunta a un fallo de la implementación, no del test.

Explica en el informe qué fixture usan las líneas 35–51 y 72–101 y por qué salen UNKNOWN_OVERDUE:

- Si el fixture tiene una última observación real (no PROXY) más antigua que 1 día hábil de NZ más 1 de gracia, el estado correcto es LATE. Arregla el código de frescura, no el test.
- Si el fixture solo tiene filas PROXY o ninguna observación real, UNKNOWN_OVERDUE puede ser correcto. En ese caso cambia solo la aserción del estado esperado en esas líneas, con el comentario «t657u (OWNER 13-dic-2026): regla NZD_CASH_ON, PROXY no cuenta como fresca». No borres ninguna aserción.

Con la suite en verde, fusiona y explica en el informe cuál de los dos casos era.

3 · Contradicción con FFVA: aclárala

- En el informe de t656u dijiste: «Correos del 11-12: XCCY, POS y FFVA llegan los tres con ROLE=FILTER y VOTE_DIR=0».
- Ahora dices: «La alerta FFVA 1.6.0 de TradingView sigue sin VOTE_DIR=0».

Las dos cosas no pueden ser verdad a la vez. Pega el correo de FFVA del 11-12 tal cual llegó: SCRIPT_VERSION, ROLE, VOTE_DIR y la hora.

Pase lo que pase, FFVA no vuelve a votar. Sander decidió el 9-dic que FFVA es un filtro. Añade FFVA a ALWAYS_NA en votes desde la fecha de fusión de #183, aunque llegue un correo antiguo sin VOTE_DIR=0. Las filas históricas no se tocan. Si eso necesita una PR, ábrela, CI en verde y fusiona.

4 · Lo demás

- Sigue con los despliegues de t665u.
- Comprueba hoy a las 19:30 WAT el NZD: el 10-12 y el 11-12 a 3,00 PROXY y NZD_OCR_RBNZ.csv creado.

Un solo informe al final, con el health.json regenerado y los contadores totales.

