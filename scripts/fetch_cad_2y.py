#!/usr/bin/env python3
"""fetch_cad_2y.py — bono canadiense a 2 años (CAD_NOM_2Y.csv) en la pasada US (24-dic-2026).

El Banco de Canadá publica hacia las 10:00 de Toronto y la regla CAD_CURVE_BONDS espera el dato en la pasada US, pero solo lo
recogía el motor ACM por la noche: aviso falso cada tarde. Aquí se recoge a su hora con el MISMO lector y el MISMO escritor
(acm_g8.fetch_valet_group y acm_g8.persist_extra: valida, fusiona y nunca acorta). El motor ACM no cambia.
"""
import sys

import acm_g8


def main():
    series = acm_g8.fetch_valet_group("bond_yields_benchmark", "BD.CDN.2YR.DQ.YLD")
    return 0 if acm_g8.persist_extra("CAD", 2, series) else 1


if __name__ == "__main__":
    sys.exit(main())
