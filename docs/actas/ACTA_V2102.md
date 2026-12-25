# ACTA v2.10.2 · 25-dic-2026

Origen: reauditoría externa de la v2.10.1 (9,0/10), entregada por Sander el 25-dic-2026. Traía un solo fallo, comprobado y cierto.

## El fallo

Si el Tesoro quitaba una subasta de su calendario el mismo día en que se celebraba y el resultado tardaba, el programa la olvidaba y la página podía decir «UP TO DATE». No se ha perdido ninguna subasta: desde enero de 2023 hay una de cada plazo todos los meses.

## Lo corregido (§08)

1. **Una subasta anunciada no se olvida.** Sigue abierta hasta que se cierra con una causa escrita (`closed` en `US_DEMAND.json`): resultado recibido, trasladada a otra fecha o retirada por el Tesoro antes de su día. Lo celebrado sin resultado queda pendiente sin caducidad.
2. **Dos listas del Tesoro en vez de una.** La lista de resultados también trae las anunciadas, vacías hasta que se celebran. Una ausencia solo se lee como retirada si las dos listas se leyeron bien.
3. **Un reloj por plazo.** Si un plazo pasa 45 días sin subasta nueva, la página lo avisa (el hueco más largo desde 2023 es de 37 días). Cubre la subasta que ninguna lista llegó a nombrar.
4. **Fechas ilegibles.** Ya no cuentan como «al día»: se avisa de que no se pueden juzgar.
5. **Textos distintos** para la espera normal del día («waiting for the result»), lo vencido («TO CHECK») y lo retirado («withdrawn by the Treasury»).

Prueba del auditor, con el programa completo y la subasta borrada de las dos listas: el 28 sigue abierta, el 29 hay un aviso y solo uno aunque llegue el 7 años, al llegar el resultado desaparece y repetir no cambia nada. `tests/test_v2102_auction_tracking.py`.

## No se toca

- Clasificaciones de §01: las pidió Sander. No se quitan sin su orden.
- «LAST RUN»: al pasar el ratón ya dice que es la última publicación del resumen, y §08 enseña su propia hora.
- Opciones y volatilidad con fechas distintas: la vista privada ya lo avisa.

Sin cambios en datos, votos, umbrales ni señales.
