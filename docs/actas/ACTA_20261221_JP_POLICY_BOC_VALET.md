# Acta — evidencia BoJ 1,50 % y consulta Valet CAD 2Y (21-dic-2026)

Consulta de fuentes primarias: **2026-12-21**. Sin cambios de metodología, umbrales, `rule_version`, ACM, s01b ni fórmulas. `scripts/acm_g8.py` no se toca.

## Hallazgo

1. **JP_POLICY** — `data/_ingest/health.json` marcaba `CURRENT` / `VERIFIED_POLICY` con tipo **1,25 %**.
   `sources/policy_evidence.json` seguía en `rate: 1.25`, `effective_on_or_before: 2026-09-24`, caducidad 2026-12-25.
   `data/JP_POLICY.csv` último **2026-12-15 = 1,2500**. El BIS `WS_CBPOL` no cubre aún la decisión del 18-dic.
2. **CAD_NOM_2Y / RY_G8_CAD** — `LATE` / `OVERDUE`, último **2026-12-16**, causa `EJECUTADA_SIN_DESCARGA_DEL_FICHERO`.
   No existe `data/_ingest/evidence/CAD_NOM_2Y.csv.jsonl`. El side-write `acm_g8.persist_extra` no registra la consulta.
   Acta T20DIC-PIPE dejó el arreglo como propuesta: evidencia del side-write, sin tocar el ACM.

## Verificación en fuente primaria (2026-12-21)

| Serie | URL | Resultado |
|---|---|---|
| BoJ decisión | https://www.boj.or.jp/en/mopo/mpmdeci/mpr_2026/k261218a.pdf | 18-dic-2026, voto **7–2**: overnight call rate **around 1.5 percent**. Nota: vigente desde **21-dic-2026**. Complementary deposit facility **1.5 percent**. |
| BoJ calendario | https://www.boj.or.jp/en/mopo/mpmsche_minu/index.htm | Siguiente MPM: **21–22 January 2027** (decisión el 2.º día). |
| BoC Valet 2Y | https://www.bankofcanada.ca/valet/observations/BD.CDN.2YR.DQ.YLD/json?recent=5 | Última observación **2026-12-16 = 3.13**. El 17-dic aún no está. Retraso de la fuente, no imputación. |

## Decisión

1. **Evidencia JP**: `rate: 1.5`, `effective_on_or_before: 2026-12-21`, misma URL oficial `k261218a.pdf`.
   `verified_at=2026-12-21T00:56:00Z`, `expires_at=2026-12-28T00:56:00Z` (tope 7 días).
   `next_review_at` se mantiene en **2027-01-22** (día de decisión; el CSV de reuniones ya lo recoge).
2. **Decisión verificada**: fila JP 2026-12-21 / 1.50 en `data/manual/policy_decisions.csv` para que `fetch_bis_policy.py JP` prolongue la serie por delante del BIS. No se edita `JP_POLICY.csv` a mano.
3. **Valet**: `scripts/probe_boc_valet_evidence.py` consulta `BD.CDN.2YR.DQ.YLD` y escribe solo
   `data/_ingest/evidence/CAD_NOM_2Y.csv.jsonl`. `src_max` es la última fecha de la respuesta Valet.
   No hay ffill, no hay fecha inventada, no se escribe `CAD_NOM_2Y.csv`. Si la consulta es correcta y no hay
   observación más nueva, la causa de frescura pasa a `CONSULTADA_SIN_NOVEDAD`.
   El paso corre después de `acm_g8` en el Daily y en la pasada LATE.
   Inventario: `sources/ingest_inventory.csv` (PARCIAL: consulta y registra, no publica la serie).

## Sin cambios

`scripts/acm_g8.py`, s01b, factor USD, umbrales, reglas de frescura, presupuestos. No se rellena CAD 2Y.
AUD_NOM_2Y (RBA F2, side-write análogo) queda fuera de este lote.

## Pruebas

- `tests/test_boc_valet_evidence.py`: parseo Valet, CSV intacto, evidencia `src_max` de la respuesta,
  causa `CONSULTADA_SIN_NOVEDAD`, fallo HTTP sin evidencia ok, entrada JP 1.5 / 2026-12-21 / PDF oficial,
  cableado Daily/LATE sin tocar `acm_g8.py`.
- `tests/test_f1_cierre.py` exige que el tipo publicado coincida con la evidencia: la serie JP se prolonga
  con el descargador oficial tras la fila de `policy_decisions.csv` (último `JP_POLICY.csv` 2026-12-21 = 1,50 %).
- Consulta Valet en vivo 2026-12-21T00:57:44Z: `BD.CDN.2YR.DQ.YLD` último **2026-12-16**; evidencia escrita;
  `CAD_NOM_2Y.csv` intacto.
- Suite: 1854 tests. En este entorno local faltan los ficheros privados CME (`OPTIONS_SURFACE.json`,
  `CME_OPTIONS_C1_shadow.json`): 6 errores ya documentados (acta T20DIC-PIPE). El resto, incluido
  `tests/test_inventory.py`, pasa. Equivalencia s01b, YAML, `registry.csv`, JS, brief en seco e imports OK.
  Render Chromium: 7 paneles, sin excepciones.

## Siguiente

Tras integrar, la pasada `fetch_bis_policy JP` debe publicar 1,50 % desde el 21-dic mientras el BIS siga en 1,25 %.
La sonda Valet debe dejar evidencia en cada Daily/LATE; si Valet sigue en 16-dic, CAD_NOM_2Y OVERDUE con
`CONSULTADA_SIN_NOVEDAD`.
