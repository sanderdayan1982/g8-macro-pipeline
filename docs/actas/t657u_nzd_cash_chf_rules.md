# t657u · reglas NZD_CASH_ON y CHF_CURVE_METH_BREAK (acta)

Fecha: 13-dic-2026 (WAT). Ejecuta ENZO. Órdenes: t655u/t657u y t666u (literales al final).

## Cambios

- sources/freshness_rules.csv:
  - NZ_CASH: timezone Africa/Malabo, pub_local 20:15, pub_offset_bd 2, pub_basis OFICIAL (página B2 del RBNZ: «Data is released daily with a one business day lag»), notes t655u.
  - CHF_SPOT_SNB1A: solo cambia files (sale CHF_CURVE_METH_BREAK.json). Se revierte la edición de notes que rompía t336u: el test queda sin tocar.
- sources/freshness_params.csv: NZ_CASH pasa de model none a bd_offset (g_min 0, APROBADO: test_f3 solo admite PROVISIONAL o APROBADO); fila nueva CHF_METH_BREAK (not_monitored).
- sources/freshness_outputs.csv: NZD_CASH_ON con timezone Africa/Malabo; CHF_CURVE_METH_BREAK.json pasa de la regla CHF_SPOT_SNB1A a la regla nueva CHF_METH_BREAK (frequency excluded, como VOTES). Así test_f1_config (cada fichero de data/ con regla) sigue en verde sin tocarlo.
- scripts/g8common/freshness.py: las filas PROXY (3.er campo == PROXY) no cuentan como observación (valued_obs / complete_obs).
- scripts/health_monitor.py:
  - la fila EXCLUDED de CHF_CURVE_METH_BREAK.json se sustituye por el control de esquema (una sola fila);
  - chf_meth_break_item(): control de esquema del JSON de metadatos (marked == true; last_snb1a_daily_date <= última fecha de CHF_SPOT_*Y_DAILY).
  - mark_unknown_overdue / uses_source_table_clock / source_clock_rule(force): un UNKNOWN que trae verified_download_utc (ancla de la descarga B2) sigue el reloj de la tabla fuente NZ_B2 (t360u), aunque NZ_CASH ya no sea model none. Ver «Caso de los tests t360u».
- tests/test_t657u_nzd_cash_chf_rules.py: 6 tests nuevos con fixtures en memoria.

## Caso de los tests t360u (t666u, punto 2)

Líneas 35–51 (test_have_max_20_nov_is_not_overdue_on_24_nov_morning) y 72–101 (test_unknown_overdue_follows_source_query_plus_24h) usan items sintéticos, sin filas de datos: status UNKNOWN, state UNKNOWN_SCHEDULE, have_max 2026-11-20 (último cash oficial real, no PROXY), verified_download_utc 2026-11-23T20:02:55Z.

- Por qué salían UNKNOWN_OVERDUE: mark_unknown_overdue elegía el reloj de la tabla B2 solo si NZ_CASH era model none. Al pasar a bd_offset, caía a la rama have_max: pub_day = 20-nov, resolución = 20-nov, +24 h ya pasadas → UNKNOWN_OVERDUE.
- Caso A o B: ninguno de los dos exactos.
  - No es B: el fixture sí tiene una observación real (20-nov), no PROXY ni vacío.
  - No es A: esa observación no está atrasada con la regla nueva. El viernes 20-nov es exactamente el dato vigente (martes 24-nov menos 2 días hábiles) en los dos instantes de los tests (24-nov 06:58Z y 25-nov ~18:30Z, antes de las 20:15 WAT del 25-nov), así que LATE tampoco sería correcto: saldría CURRENT.
  - El fallo era de implementación (se perdió el reloj de tabla para un UNKNOWN con ancla B2), no del test y no de la regla.
- Arreglo: código de frescura (health_monitor), no el test. Las aserciones de las líneas 35–51 y 72–101 no se tocan.
- Con la regla nueva NZD_CASH_ON atrasado sale LATE/OVERDUE por el motor (test nuevo: último dato real 9-dic, lunes 14-dic 21:00 WAT → OVERDUE, esperado 10-dic). Las filas PROXY no cuentan como frescas.

## STOP: test fuera de la lista autorizada

La suite completa de CI (1780 tests) solo falla en test_f3_freshness.py:92 (test_unknown_schedule_not_monitored_absent):
assertEqual(ev("NZD_CASH_ON.csv", T("2026-09-22T12:00Z"), ["2026-09-11"])["state"], "UNKNOWN_SCHEDULE") da STALE, porque NZ_CASH ya no es model none.
No está entre las líneas autorizadas, así que no se toca y esta PR no se fusiona hasta que Sander lo autorice (cambio propuesto: solo el estado esperado, a "STALE", con el comentario t655u).
El segundo fallo (g_status OFICIAL no admitido por test_f3 Mapping) se evita usando APROBADO, sin tocar el test.

## Cambios de tests autorizados (comentario «t655u (OWNER 13-dic-2026): reglas NZD_CASH_ON y CHF_CURVE_METH_BREAK»)

- test_t336u_chf_month_end_control.py:45: assertIn → assertNotIn de CHF_CURVE_METH_BREAK.json en files_daily.
- test_t334u_freshness_new_rows.py:13 y :17: huellas SHA-256 de freshness_rules.csv y freshness_params.csv.
  - Huella por regla: cambian solo las filas rules NZ_CASH y CHF_SPOT_SNB1A (campo files) y la fila params NZ_CASH. El test hashea el fichero entero sin las filas nuevas; el resto de filas es idéntico byte a byte a main.
  - Además de las filas NZ_CASH y CHF_SPOT_SNB1A, la huella incluye la fila nueva excluida CHF_METH_BREAK (rules) y su fila not_monitored (params).
  - rules: 2aef01b5… → febe414ca38fd9e58e5b8e9fd6da481ec786bd02f9f02a23b91ad04285406d43.
  - params: 1820d136… → f13a650faab3f99272316e3293459351996c3bf5d3a6fd9d8d55880a30db016b.
- test_t360u_verified_sparse_source_clock.py:30–33 (test_nz_cash_model_none_uses_b2_source_rule): NZ_CASH ya no es model none; esperado NZ_CASH y uses_source_table_clock False.
- test_t352u_unknown_overdue.py: sin cambios (no hizo falta).

### Diff antes/después (vs main)

```diff
diff --git a/tests/test_t334u_freshness_new_rows.py b/tests/test_t334u_freshness_new_rows.py
index b03d3f295..0ae153afa 100644
--- a/tests/test_t334u_freshness_new_rows.py
+++ b/tests/test_t334u_freshness_new_rows.py
@@ -10,11 +10,13 @@ NEW = ("CHF_SPOT_SNB1A", "DE10Y_PAR", "ES10Y_DAILY", "ES_DE_10Y_SPREAD")
 # (22-nov-2026, tip 8023181c) — las reglas existentes no se tocan.
 # orden Sander 23-nov: huellas actualizadas por la división CAD_CURVE en BILLS/BONDS, PR #125
 # t645u (OWNER 12-dic-2026): regla METALS, solo texto pub_basis sin COT
-MAIN_RULES_SHA256 = "2aef01b58d9a476967076363ae605cc66a7181d3b7431093d94539403437fbba"
+# t655u (OWNER 13-dic-2026): reglas NZD_CASH_ON y CHF_CURVE_METH_BREAK: solo cambian las filas NZ_CASH y CHF_SPOT_SNB1A y se añade la fila excluida CHF_METH_BREAK
+MAIN_RULES_SHA256 = "febe414ca38fd9e58e5b8e9fd6da481ec786bd02f9f02a23b91ad04285406d43"
 # orden Sander 24-nov t373u: exigibilidad de SOFR tras el turno US de las 16:47
 # Huella de freshness_params.csv actualizada: solo cambia la fila SOFR (g_min 60→270, g_basis, notes).
 # t645u (OWNER 12-dic-2026): params fila 35, solo texto g_basis sin COT
-MAIN_PARAMS_SHA256 = "1820d13686c5673277ed9d7a7ad68b900f0f6d3407acaee851bbec92784b9567"
+# t655u (OWNER 13-dic-2026): reglas NZD_CASH_ON y CHF_CURVE_METH_BREAK: solo cambia la fila NZ_CASH y se añade la fila CHF_METH_BREAK (not_monitored)
+MAIN_PARAMS_SHA256 = "f13a650faab3f99272316e3293459351996c3bf5d3a6fd9d8d55880a30db016b"
 
 
 def _rows(name):
diff --git a/tests/test_t336u_chf_month_end_control.py b/tests/test_t336u_chf_month_end_control.py
index b28f2473d..918f081ba 100644
--- a/tests/test_t336u_chf_month_end_control.py
+++ b/tests/test_t336u_chf_month_end_control.py
@@ -42,7 +42,8 @@ class MonthEndControlRule(unittest.TestCase):
         self.assertEqual(p["model"], "prev_month_end")
         files_daily = (RULES["CHF_SPOT_SNB1A"].get("files") or "").split(";")
         self.assertNotIn("CHF_CURVE_MONTH_END_CONTROL.csv", files_daily)
-        self.assertIn("CHF_CURVE_METH_BREAK.json", files_daily)
+        # t655u (OWNER 13-dic-2026): reglas NZD_CASH_ON y CHF_CURVE_METH_BREAK
+        self.assertNotIn("CHF_CURVE_METH_BREAK.json", files_daily)
         self.assertIn("CHF_SPOT_1Y_DAILY.csv", files_daily)
         self.assertEqual(OUT["CHF_CURVE_MONTH_END_CONTROL.csv"]["rule_id"], "CHF_CURVE_MONTH_END")
         self.assertEqual(r["files"], "CHF_CURVE_MONTH_END_CONTROL.csv")
diff --git a/tests/test_t360u_verified_sparse_source_clock.py b/tests/test_t360u_verified_sparse_source_clock.py
index 3bbb4d926..2962b6fd3 100644
--- a/tests/test_t360u_verified_sparse_source_clock.py
+++ b/tests/test_t360u_verified_sparse_source_clock.py
@@ -28,9 +28,11 @@ class SparseOverdueUsesSourceClock(unittest.TestCase):
         self.params = HM.load_freshness_params(ROOT)
 
     def test_nz_cash_model_none_uses_b2_source_rule(self):
+        # t655u (OWNER 13-dic-2026): reglas NZD_CASH_ON y CHF_CURVE_METH_BREAK
+        # (NZ_CASH pasa de model=none a bd_offset: reloj propio; la tabla B2 solo ancla un UNKNOWN con verified_download_utc)
         src = HM.source_clock_rule(self.rules["NZ_CASH"], self.rule_list, self.params)
-        self.assertEqual(src["rule_id"], "NZ_B2")
-        self.assertTrue(HM.uses_source_table_clock(self.rules["NZ_CASH"], self.params))
+        self.assertEqual(src["rule_id"], "NZ_CASH")
+        self.assertFalse(HM.uses_source_table_clock(self.rules["NZ_CASH"], self.params))
 
     def test_have_max_20_nov_is_not_overdue_on_24_nov_morning(self):
         # Same snapshot as health.json 24-nov 06:58Z: last official cash 20-nov,
```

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


## Orden t666u (literal)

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



## Orden t667u (literal)

[t667u] 13-dic-2026 08:50 WAT · verbatim

RESPUESTA A ENZO · t665u y t666u · 13-dic-2026

Buen trabajo con t360u: lo arreglaste en el código sin tocar las aserciones.

1 · test_f3_freshness.py:92: sí

Es consecuencia directa de la regla aprobada: NZ_CASH ya no es model none, y un dato del 22-sep tiene que salir STALE.

- Cambia solo el estado esperado de esa línea a "STALE", con el comentario «t655u (OWNER 13-dic-2026): NZ_CASH deja de ser model none».
- Suite en verde y fusiona #185.
- Comprueba que CHF_CURVE_METH_BREAK queda en CURRENT en el health.json publicado.

2 · Telegram en g8-metals-weekly (test_metals_weekly_does_not_load_telegram, t467u): sí, con condiciones

- El aviso coint_error tiene que llegar. Es para lo que se aprobó.
- La unidad carga las variables de Telegram por el mismo mecanismo que las demás unidades que ya avisan (su EnvironmentFile o equivalente), nunca escritas en código, en el repo ni en logs.
- No borres el test: cambia lo que protege. En vez de «no carga Telegram», que compruebe:
  - que las variables de Telegram solo vienen de ese fichero;
  - que no aparecen en ningún log ni salida del job.
  Comentario: «t665u (OWNER 13-dic-2026): metales avisa por Telegram».
- Después repite la prueba «TEST t649u coint alert» y confirma en el informe que llegó.

3 · GBP_BILL_6M y ACM_G8_GBP: LATE desde el 4-dic. Arréglalo ya

Llevan 9 días atrasadas. Con tu regla fija no pueden esperar a las publicaciones del BoE del 18-dic y del 4-ene. Elige uno de estos dos caminos:

- Si la fuente ha publicado y no la estamos leyendo: arregla la ingesta y que pasen a CURRENT.
- Si la fuente de verdad publica con ese retraso: la regla de frescura está mal hecha. Ajústala al calendario real de publicación de la fuente, con enlace a la página oficial que lo diga. Si existe, cambia a una fuente diaria o semanal gratuita del mismo dato.

No se deja ninguna serie en LATE esperando.

4 · Alertas de FFVA y POS en TradingView: lista para Sander

Llegó una FFVA 1.6.0 en 6A1!, así que hay gráficos con alertas viejas. Dale a Sander una lista por gráfico, sacada de los correos de los últimos 3 días, con estos datos:

- script (FFVA y POS);
- símbolo del gráfico;
- SCRIPT_VERSION;
- si trae ROLE=FILTER y VOTE_DIR=0.

Él borra las alertas viejas y las crea de nuevo con FFVA 1.6.1 y POS 1.2.7.

5 · Lo demás

- Comprobación de NZD de las 19:30 WAT: igual que estaba.
- Informe final único, con el health.json regenerado y los contadores totales, cuando cierres todo lo de arriba.

### Ejecución punto 1 (t667u)

- tests/test_f3_freshness.py:92: estado esperado "UNKNOWN_SCHEDULE" → "STALE", comentario «t655u (OWNER 13-dic-2026): NZ_CASH deja de ser model none». Ningún otro test tocado.


## Orden t669u (literal)

[t669u] 13-dic-2026 11:28 WAT · verbatim

RESPUESTA A ENZO · t667u · 13-dic-2026

1 · test_f3_freshness.py:1030: sí

Es la misma consecuencia que ya aprobé en la línea 92.

- Cambia solo esa aserción a {"CHF_ACM"}, con el comentario «t655u (OWNER 13-dic-2026): NZ_CASH deja de ser model none; ya no es ampliación».
- Pasa la suite completa en local, con el historial completo, porque en CI ese test se salta. Después push, CI, merge de #185 y regenera el health.json.
- Arregla también lo de CI: un test que solo corre en local no protege nada. Haz que el checkout de CI tenga el historial que ese test necesita (fetch-depth: 0 o el mínimo necesario), para que se ejecute siempre.

2 · GBP_BILL_6M y ACM_G8_GBP: «CURRENT por hueco de la fuente» no vale así

Una serie cuyo último dato es del 4-dic no está fresca. Marcarla CURRENT esconde el problema, y la regla de Sander es que no haya feeds atrasados.

En el informe necesito:

- El enlace a la página oficial del BoE que demuestre el hueco. Por ejemplo, una página que diga que no publica el 0.5Y desde el 7-dic o que la serie está suspendida.
- Si el BoE ha dejado de publicar ese plazo: una fuente sustituta, diaria o semanal y gratuita, del rendimiento a 6 meses del Reino Unido (letras del Tesoro, DMO, SONIA a plazo o la más cercana). Propón cuál y cómo entra.
- Mientras tanto, estado honesto: que salga como SOURCE_GAP (o equivalente), visible en el dashboard y en el health.json, no como CURRENT. Los bots tienen que ver que ese dato es del 4-dic.

3 · Cosas que faltan en el informe

- La lista de alertas de FFVA y POS que dices que está hecha. Pégala. Sander ya lo comprobó en sus correos: hay una FFVA v1.6.0 en 6A1! que se va a borrar.
- Qué significa UNVERIFIED en el health.json de las 09:34:26, y por qué no está en CURRENT o DEGRADED.

Informe final único con #185 fusionada y los contadores totales.

### Ejecución t669u punto 1

- tests/test_f3_freshness.py:1030: {"CHF_ACM", "NZD_CASH_ON"} → {"CHF_ACM"}, comentario «t655u (OWNER 13-dic-2026): NZ_CASH deja de ser model none; ya no es ampliación». Ningún otro test tocado.
- .github/workflows/validate.yml: checkout con fetch-depth: 0 (History necesita ed9ed64) y timeout del job 18 → 35 min.
