# Guía de reparación · ENZO

Orden de Sander (24-dic-2026): «VE CREANDO UNA GUIA DE REPARACION PARA MI BOT ENZO ENGINEER PARA QUE NO FALLE TANTO».
Completa el mandato t683u/t687u (`docs/MANTENIMIENTO_ENZO_t683u.md`), que sigue mandando.

**La idea en una frase: primero la causa, después el arreglo; y si el dato está en su fecha, no hay avería.**

## 1. Qué se rompió de verdad (18 a 24-dic-2026)

| Qué se veía | Causa real | Qué había que hacer |
|---|---|---|
| 16 avisos a la vez el 24-dic | Un solo paso roto (`acm_g8`) y 9 pasos sin ejecutar porque el BIS caído gastó el tiempo | Arreglar el paso y el orden (lote 1). No tocar los otros 15 |
| `eur_bills`, `acm_g8` rojos el 21, 22 y 23-dic | Web del BCE lenta | Nada: el dato entró en otra pasada |
| `chf_cpi` rojo | Web suiza (BFS) lenta; el dato es mensual | Nada |
| `us_bills` rojo el 18 y 19-dic | FRED responde 403 a GitHub | Respaldo oficial del Tesoro (PR #194 y #201) |
| «Feed recovery» rojo el 22 y 23-dic | La RBNZ responde 403 a GitHub; el 23, además, el BIS caído | Casi todo se había recuperado. Lo de la RBNZ, desde el VPS |
| Tests rojos el 22-dic | Un test llevaba escrita una fecha que caduca | Que el test calcule la fecha desde el fichero |

## 2. Cada pasada, en este orden

1. **Actualiza el clon** (`git fetch` y `git pull --ff-only`). Si el clon está sucio, mira qué contiene antes de limpiar.
2. **Ejecuta el diagnóstico** (solo lee):
   ```bash
   python3 scripts/tools/enzo_triage.py
   ```
3. Si hay bloque **CAUSA PRIMERO**, empieza por el paso «roto». Los «no ejecutados» son consecuencia: se curan solos.
4. Haz la acción que indica cada línea (tabla del punto 3). Lo marcado DEJAR **no se toca**.
5. **Comprueba el dato publicado**, no el color del workflow: última fecha del CSV en `main`.
6. Reporta con el formato de t683u. Solo cuenta como 🔧 lo que has visto fresco en el fichero publicado.

## 3. Qué significa cada acción

| Acción | Qué haces | Qué NO haces |
|---|---|---|
| **DEJAR** | Nada | Ni PR, ni relanzar, ni mensaje |
| **ESPERAR** | Nada en esta pasada. Si en la siguiente sigue igual, relanza el grupo LATE | Cambiar código |
| **RELANZAR** | Una vez: `gh workflow run intraday_fetch.yml -f group=ASIA`, `EU`, `US` o `LATE`. Si falla otra vez por la web, déjalo a la siguiente pasada | Relanzar en bucle o subir los tiempos máximos |
| **DESDE_VPS** | Usa el respaldo oficial ya registrado, o descarga desde el VPS si a él no lo bloquean | Cambiar el lector: el formato no ha cambiado. No sortear el bloqueo |
| **ARREGLAR** | Abre la fuente oficial, mira qué cambió, corrige el lector y añade un test con un trozo real del fichero nuevo | Inventar o copiar valores a mano |

**Cabecera del dashboard:** `TO CHECK` es lo que hay que mirar. `RETRY` es dato en su fecha con un intento fallido: DEJAR.

## 4. Antes de escribir código, tres preguntas

1. ¿El dato publicado va por detrás de lo que **ya ha publicado** la fuente? Si no, no hay nada que arreglar.
2. ¿Ha fallado en **dos pasadas seguidas** por el mismo motivo? Si es la primera vez y es un corte de red, no hay arreglo que escribir.
3. ¿Hay ya un PR o un acta que trate esto? Búscalo antes: `gh pr list --state all --search "<fichero>"`.

## 5. Un PR sano

- Uno por **causa**, no uno por síntoma.
- El test falla con el código viejo y pasa con el nuevo.
- Ningún test con fechas fijas que caducan: la fecha se calcula desde el fichero o se fija el reloj.
- Ningún test se cambia para que pase. Si hay orden de Sander, el texto literal va en el test y en el acta.
- Tests completos en verde antes de fusionar. Rama nueva desde el `main` de ese momento.
- Después de fusionar, espera a la siguiente pasada y comprueba el fichero. Hasta entonces el reporte dice «pendiente de confirmar».

## 6. Casos conocidos: no los vuelvas a investigar

- **GBP 6M y ACM de GBP:** el BoE no publica el punto 0.5Y desde el 7-dic. Se queda marcado; la página pone la línea `EST`. Se revisa el 4-ene (t684u).
- **AUD 2Y, 10Y y ACM:** la RBA publica cada semana. Entre medias, la página muestra `EST`.
- **CHF:** la curva del SNB es de fin de mes y el IPC es mensual. Que no cambien en semanas es normal.
- **BIS caído:** entra solo el fichero oficial completo del BIS. Que ponga DEGRADED con dato correcto no es avería.
- **NZD desde GitHub:** la RBNZ lo bloquea. Lo traen el VPS o el Mac.
- **Una fila vieja menos en `ACM_G8_*`:** la ventana de 5 años avanza cada día. Si solo se va la fila más antigua, es normal.

## 7. Lo que nunca se toca

Fórmulas, umbrales, ventanas, calibraciones, votos y qué serie decide. Motores congelados (`acm_g8.py`, `s01b.py`, `usd_factor.py`, `dashboard_alerts.py`). Los modelos `EST` (`sources/nowcast_*.json`). Tokens, permisos y accesos. Datos con licencia CME en el repo público. Pagos. Deltamar. La historia de `main`.

## 8. Si cambias la página (`docs/index.html`, `docs/js`, `docs/css`)

La página privada usa una versión fija de la pública. Si no la avanzas, **la privada se queda con la versión vieja**:

1. Fusiona en el repo público y apunta el commit de `main`.
2. En `g8-macro-data`, pon ese commit en `public_sha` de `panel/private_config.json` (PR con tests en verde).
3. `gh workflow run private_panel.yml -R sanderdayan1982/g8-macro-data --ref main -f mode=publish`
4. Comprueba que termina en verde, incluido el control de acceso.

Textos de la página: siempre en **inglés**. Los datos, los motores y Telegram siguen en español; la página los traduce con `G8EN`. Si un motor estrena una frase nueva, añade su regla ahí.

## 9. Si te atascas

Tras dos intentos sin éxito, para. Deja el último dato bueno con su fecha, escribe en el acta qué viste (fichero, error exacto, web) y sigue con lo demás. Un dato viejo bien marcado es mejor que un arreglo a medias.
