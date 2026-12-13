# Acta t694u · job nzd-b2 del VPS: ODR, ORRF y swaps NZD (13-dic-2026)

Orden de Sander (13-dic-2026): bajo t687u, ENZO cambia él mismo el job del VPS que no publicaba los swaps NZD.

- Causa: mesa-macro-fx leía INM.DS01, DS02, DS10 y DS61 (swaps) e INM.DD1 y DD2 (ODR y ORRF) del B2 directo de la RBNZ, que devuelve 403 al runner. El job g8-nzd-b2-daily solo publicaba bills, bonos, cash ON, IIB y OCR_RBNZ.
- Arreglo:
  - scripts/fetch_nzd_b2.py: OPTIONAL_BY_ID fija por Series Id esas 6 columnas del mismo libro hb2-daily-close.xlsx. No hay descargas nuevas.
  - mac/push_nzd_to_github.py: los 6 ficheros entran como opcionales en la familia NZ-B2, así que su ausencia no bloquea la familia.
  - Plausibilidad: los swaps usan la fila hermana NZD_BOND_5Y y ODR/ORRF usan NZD_CASH_ON. NZD_SWAP_2_10_BPS está en pb y va sin control, nunca con límites en %.
  - sources/date_horizon.csv: horizonte de 1 día, como el resto del B2.
- Despliegue: no toca /srv/g8/bin. El job hace fetch_ff_only del clon de g8-macro-pipeline antes de ejecutar fetch_nzd_b2.py y push_nzd_to_github.py, así que entra en la próxima ejecución del timer (19:30 WAT, reintento 21:00 WAT). NZD_B2_OWNED (data/NZD_*) ya cubre los ficheros.
- Tests: tests/test_t694u_nzd_b2_swaps_corridor.py.
