# ACTA · Tercera auditoría de Astra, página v2.9.4 (25-dic-2026)

**Órdenes literales de Sander (25-dic-2026):**
- «QUE REMEDIO MIJO , ARREGLA A VER SI DE VERDAD SE ARREGLA .»
- «TODO ES IMPORTANTE PORQUE UN ERROR EN EL DASHBOARD SE ARRASTRA HASTA LA COMPARACION DE DIVISAS , QUE ENTONCES SIEMPRE SERA ENGAÑOSA SI EL DASHBOARD TIENE ERRORES .»
- «ASTRA NO SABE QUE DEJAMOS EL COMPARE CURRENCY PARA EL FINAL ASI QUE ESO NO LO TENGAS EN CUENTA .»

| Nº | Qué pasaba | Arreglo |
|---|---|---|
| 1 | Las líneas swap de la Fed (`SWPT.csv`) solo entraban a mano: cinco cargas desde el 22-nov, ninguna del timer del VPS. Un retraso de la Fed dejaba el dato fuera una semana | `scripts/swpt_catchup.py` en intradía: consulta solo si ya tocaba y falta |
| 2 | Canadá: nominal a 10 años junto a real e inflación del bono largo (RRB 2050), sin decirlo | Etiqueta «LONG BOND» en §00, §01 y §01-b |
| 3 | CTF: GBP y AUD salían «OFF» sin dato | «NO DATA» y «0 on of 5 evaluated» |
| 4 | El titular de §01-b perdía la marca de estimación | Marca ᵉ y, debajo, el extremo solo con datos oficiales |
| 5 | §00: la fecha de una prima antigua solo se veía al pasar el ratón | Fecha en pantalla si tiene más de dos días hábiles de retraso respecto al dólar |
| 6 | Mismo número con dos redondeos (−12,5 → −12 y −13; plata 0,13 y 0,14) | Un solo redondeo |
| 7 | `RY_G8_EUR` se marcaba tarde el 24-dic: el Bundesbank no publica ni el 24 ni el 31 (ningún dato en 2018–2025) | Calendario `BBK_PAR_CLOSED` |
| 8 | Oro y plata: «NEUTRAL» en verde con régimen no válido | «NOT VALID» en gris; la banda del z queda como contexto |
| 9 | POS: 17,3 semanas (prueba abierta) junto a 5 semanas (comparadas) | Texto que separa las dos |
| 10 | Opciones: el hueco del 3-dic parecía de hoy | Plegado como incidencia pasada a los siete días |

**Error que llegaba a la ficha de pares (repo privado):** `d_real` se calculaba como nominal − breakeven. En Canadá eso mezcla el bono a 10 años con el largo: daba +3 pb cuando el real largo subió 10. No existe un real canadiense a 10 años: la ficha lo deja vacío, lo dice, y Canadá sale de la mediana G8 de esas dos filas. El resto de la ficha no se toca.

**Segundo error heredado por la ficha (visto en la revisión visual):** los registros de cierre `data/s01b/log/` hasta el 23-dic-2026 guardan para Canadá la variación del bono largo como si fuera el de 10 años (+14 pb el 23-dic; el de 10 años subió 5). El dato se corrigió el 24-dic (`d8d74fa7`), pero los registros están sellados y no se reescriben. La ficha deja vacíos el 10 años de Canadá y su residuo en esos cierres, y lo dice. Desde el cierre del 24-dic el registro ya es correcto.

**Añadido:** el real y el breakeven de Australia llevan la marca de estimación junto al número (§00 y §01); antes solo la llevaba la línea de fecha.

**Tras publicar:** una serie semanal que la fuente aún no ha publicado (una sola publicación pendiente, ya consultada) sale como «esperando a la fuente», igual que las diarias. Con dos pendientes vuelve a «revisar».

**No cambia:** fórmulas de los motores, umbrales, señales ni filas que lee ARGOS (`#s01b-panel`, `#fls-table`).

**Comprobado y sin avería:** España a 10 años (el Banco de España no tenía dato posterior al 21-dic en la consulta del 24-dic a las 22:40 UTC) y Japón (la identidad cuadra con todos los decimales).

Pruebas: `tests/test_auditoria_v294.py`, `tests/test_swpt_catchup.py`. No se ha cambiado ningún test existente.

## v2.9.5 · la alerta CTF enseña la estimación

**Orden literal de Sander (25-dic-2026):** «MUESTRA LA ESTIMACION Y QUE SE SEPA QUE ES ESTIMACION , NO DATA NO APLICA YA QUE SI HAY DATA LO QUE ES ESTIMADO ASI QUE MENCIONANDOLO ES HONESTO Y SUFICIENTE CREO YO».

Sin dato oficial reciente, §01-b y §00 muestran «EST · BELOW / ABOVE / TOO CLOSE TO CALL» con la prima estimada, su error y el umbral publicado. «NO DATA» queda solo si tampoco hay estimación. La estimación no enciende la alerta: ON/OFF, Telegram y el motor siguen con dato oficial. El test `test_no_data_is_never_painted_as_off` se adapta por esta orden: ahora prueba el caso sin estimación.

**Segunda orden literal (25-dic-2026):** «TODOS LOS VALORES ESTIMADOS DENTRO DEL DASHBOARD SE DICEN , SE LES PONE : EST».

- Una sola marca en toda la página, «EST», junto al número. Desaparece la «ᵉ». `argos_rates.py` acepta las dos.
- **Franco suizo:** la prima y la senda de tipos posteriores a la última curva mensual del SNB (`QUALITY` con NOWCAST) son estimadas y no lo decían en §00, §01, §01-b, §03 ni en la ficha de pares. Ahora sí. En el gráfico de §03 la cola estimada va aparte, punteada y con su fecha de inicio.
- La ficha de pares ya no usa esas cifras del franco en la mediana «de las divisas con dato oficial».
- `PROXY`, `LONG BOND` y `CPI y/y` no cambian: son datos medidos de otro instrumento, no estimaciones.
- La ficha fija de `tests/test_argos_rates.py` cambia por esta orden: solo la marca de estimación del franco, ningún número.
