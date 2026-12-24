# ACTA · Los cambios de tipo entran solos (25-dic-2026)

**Órdenes literales de Sander (25-dic-2026):**
- «PARA QUE NECESITA MI APROBACION UN DATO QUE CLARAMENTE NECESITO ?? … TODOS LOS CAMBIOS QUE HAGAN ELLOS DEBERIAN ENTRAR EN LOS DASHBOARDS AUTOMATICAMENTE.»
- «NO SOLO EL TIPO, SINO TODOS LOS DATOS QUE ENTREN A MIS DASHBOARDS … DEJALO COMO REGLA PARA CUANDO MIRES LOS OTROS DASHBOARDS.»

Sustituye el límite de `ACTA_TIPOS_COMPROBACION_DIARIA.md` que dejaba el cambio de tipo en manos del dueño.

## Cómo estaba

| Divisa | Serie | Nota de vigencia |
|---|---|---|
| USD, EUR, CAD | ya entraba sola | no usa |
| GBP, AUD | ya entraba sola (banco central directo) | a mano |
| NZD | entraba sola por el libro B2 del RBNZ | a mano |
| JPY, CHF | esperaba al BIS (días o semanas) o a una fila escrita a mano | a mano |

## Cómo queda
La lectura de la web oficial manda en los cinco. El tipo nuevo entra en la serie desde su fecha efectiva y la nota se actualiza sola. 

**Cuándo se consulta** (Sander: «QUE SENTIDO TIENE QUE SE MIRE 6 VECES AL DIA ?? NO TODOS LOS DIAS CAMBIAN TIPO»): una vez al día, por si hay un movimiento de urgencia. En intradía, solo los bancos con reunión hoy o en los tres días anteriores, o con algo pendiente.

## Protección contra una lectura equivocada
Automática, nunca una aprobación. Entra a la primera si el cambio es de hasta 0,50, en pasos de 0,05 y con una reunión en los últimos 10 días. Si no, hace falta que otra consulta, al menos 30 minutos después, lea lo mismo. La protección de saltos de la serie (0,50) sigue igual: también se resuelve sola con una segunda descarga.

## Lo que no cambia
Umbrales, fórmulas, señales y motores congelados. Una fecha de reunión distinta de la nuestra avisa y no alarga la vigencia; el calendario sigue en `data/manual/cb_meetings.csv`.

## Pruebas
`tests/test_policy_daily_check.py`: 22 casos simulados (recorte del BoE, subida anunciada del BoJ, RBA al día siguiente, SNB, RBNZ, movimiento de urgencia, recorte de un punto, lectura errónea, web caída, web rediseñada). Los tests de otros módulos no cambian.
