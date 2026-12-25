# ACTA v2.10.1 · 25-dic-2026

Origen: auditoría externa de la v2.10.0 (8,6/10), entregada por Sander el 25-dic-2026. Cada punto se comprobó antes de tocar nada.

## Corregido

**1. Plazo de las subastas (§08).** Se agrupaba por `originalSecurityTerm`, el plazo con el que nació el bono. Cuando el Tesoro vende deuda más corta con el código de un bono viejo, ese campo engaña. Ahora manda `securityTerm` si es un plazo exacto de los nuestros. Revisadas todas las operaciones desde 2023: hay **dos** casos, no uno.

| Fecha | Código | Estaba en | Es |
|---|---|---|---|
| 26-ene-2026 | 91282CGH8 | 5 años | 2 años |
| 25-feb-2025 | 91282CGQ8 | 7 años | 5 años |

La historia se ha reconstruido desde el inicio. Una misma subasta (fecha y código) solo puede estar una vez. Cambian cuatro lecturas pasadas: 5Y 25-nov-2025, 2Y 26-may-2026, 5Y 24-jun-2026 y 5Y 26-ago-2026. Las dos operaciones recolocadas pasan a leerse en su plazo. **Las siete lecturas vigentes no cambian.**

**2. Aviso de la cola del repo.** Esperaba 6,5 días. Ahora sigue el calendario de la Fed de Nueva York (`US_REPO` en `sources/calendars.csv`), con un día de gracia: `repo_next_due_utc`.

**3. Textos de §08.** SOFR es una mediana ponderada por volumen, no una media. El percentil cuenta los días inferiores más la mitad de los empates. P99 no dice quién paga ni por qué. Unas subastas buenas no explican por qué subió el rendimiento. Los indirectos no son solo extranjeros. Las subastas posteriores al último dato de los dealers se nombran.

**4. Clasificación de §01.** Si una divisa no tiene dato en el día exacto y usa el anterior, lleva un asterisco y enseña sus fechas al pasar el ratón.

**5. Notas al pie.** NZD y CHF los trae el servidor, no el Mac. El rendimiento real de CHF sí se muestra (ex post).

## No se toca

- Fechas distintas de opciones y volatilidad: la vista privada ya lo avisa («session differs from §06»).
- Gráficos de oro y plata y matriz de betas de §07: es preferencia de presentación, no un error. No se quita ni se pliega nada sin orden de Sander.
- Fondos de ICI: la web rechaza la lectura con programas (403).

Sin cambios en votos, umbrales ni señales. Ningún motor lee §08.
