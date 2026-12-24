"""freshness — motor de frescura F3 (en paralelo; no avisa ni sustituye al motor oficial). stdlib, Python ≥ 3.9.

Dos ejes que nunca se mezclan:
  A · estado de CALENDARIO por fichero de salida (qué observación es exigible ahora y si está):
      CURRENT               la fecha máxima publicada ≥ la última observación exigible
      NO_PUBLICATION        como CURRENT, y hoy (día local de la salida) no es día de publicación
      DUE                   pasó la hora esperada de publicación, aún dentro del margen G, y falta la observación
      PENDING_TIME_UNKNOWN  hora desconocida: estamos en el día local de publicación y la observación aún no está
      OVERDUE               falta exactamente la última observación exigible
      STALE                 faltan ≥ 2 observaciones exigibles
      BEHIND_INPUTS         derivado: su salida no cubre lo que sus entradas del repo permitían en la última FINAL
      UNKNOWN_SCHEDULE      sin observación exigible documentada (evento sin calendario, serie dispersa…)
      NOT_MONITORED         fuera de vigilancia por decisión documentada (terminada, manual, excluida…)
      NO_OBS_DATE           el fichero no tiene fecha de observación legible
      INPUT_REVISED         derivado: una entrada PUBLICADA se revisó después de su última escritura (posible desactualización)
      INPUT_REVISION_UNRESOLVED  derivado: hay revisión publicada de una entrada y no se sabe si fue antes o después
  Causa de un atraso (C3-1), de lo EJECUTADO y nunca de un cron programado: SIN_PASADA_PROGRAMADA (configuración),
  PROGRAMADA_SIN_EJECUCION_REGISTRADA (incierta: cron retrasado/omitido o sin evidencia), EJECUTADA_CON_FALLO,
  EJECUTADA_SIN_DESCARGA_DEL_FICHERO, CONSULTADA_SIN_NOVEDAD, RECIBIDA_RETENIDA, DESCARGADA_PUBLICACION_FALLIDA,
  ESCRITA_SIN_CONSTAR_EN_REPO, PUBLICACION_FALLIDA (fallo de la familia sin resultado por fichero; recepción no
  acreditada) (registradas). RULE_PROVISIONAL =
  la regla no es oficial.
  B · HECHOS de ingestión (último intento, resultado, errores, candidatos retenidos): se adjuntan y ningún estado
      del eje A los borra.

Reglas (sources/freshness_rules.csv + freshness_params.csv + freshness_outputs.csv):
  · bd_offset: la observación del día hábil D se publica el día hábil P = D + pub_offset_bd (calendario de la salida).
      – Con hora (pub_local): DUE desde P a esa hora, exigible desde esa hora + G.
      – Sin hora: PENDING_TIME_UNKNOWN durante el día local P; exigible al terminar P. NUNCA un día extra.
  · weekly_before:N — publicación semanal (frequency weekly:XXX, o weekly:WED+FRI si son dos) con datos hasta el último día hábil ≤ P − N días.
  · prev_month_end — publicación el primer día hábil del mes con datos hasta el último día hábil del mes anterior.
  · derived — sin procedencia: exigible = mínimo de las fechas máximas de sus entradas MOTORAS (columna drivers;
    por defecto todas) del repo en la última pasada FINAL (hora programada + G), y marca INPUT_VERSION_UNKNOWN.
    Fecha de la salida = última fila completa ∩ última sesión común de las motoras (t360u/t364u); si el
    catálogo no define motoras, de todas las entradas. Estado = peor estado operativo de las entradas, cada
    una con su propio calendario (t364u): se hereda DUE (operativo PENDING) mientras una entrada OVERDUE con
    causa SIN_PASADA_PROGRAMADA sigue dentro de la gracia B1 (1 día hábil desde overdue_since), no el OVERDUE
    de frescura. Entradas al día en su calendario (CURRENT / NO_PUBLICATION, p. ej. mensuales) no empeoran el
    estado. Con procedencia (sha y fecha de cada entrada + generated_utc): estado = peor operativo de las
    entradas y fecha = última sesión común de las motoras, SOLO si se generó después de su entrada más
    reciente; BEHIND_INPUTS si alguna entrada es más nueva; INPUT_VERSION_UNKNOWN si no guarda procedencia.
    AUD_NOWCAST sigue EST y no vota (t347u).
    INPUTS_REVISED_AFTER si hay evidencia de una revisión de una entrada posterior a la última escritura.
  · event / none — UNKNOWN_SCHEDULE (sin obligación inventada). · not_monitored — NOT_MONITORED con su motivo.
G solo gobierna DUE → OVERDUE: no retrasa ninguna consulta ni hace CURRENT un dato que falta.
"""
import csv
import os
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from . import schedule as SC

UTC = timezone.utc
LOOKBACK_BD = 40                     # observaciones exigibles que se miran hacia atrás (≥ 2 meses de días hábiles)
FINAL_CRON = (21, 30)                # pasada FINAL programada (UTC), días laborables — acta S01B, no se toca
LATE_STATES = ("OVERDUE", "STALE", "BEHIND_INPUTS")
# no saludables sin ser un atraso de calendario: entrada publicada revisada después (o sin orden conocido)
UNHEALTHY_STATES = LATE_STATES + ("INPUT_REVISED", "INPUT_REVISION_UNRESOLVED")


def _rows(root, name):
    with open(os.path.join(root, "sources", name), encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def load_config(root):
    rules = {r["rule_id"]: r for r in _rows(root, "freshness_rules.csv")}
    params = {r["rule_id"]: r for r in _rows(root, "freshness_params.csv")}
    outputs = _rows(root, "freshness_outputs.csv")
    return rules, params, outputs, SC.load_calendars(root)


def sla_deadline(since_iso, calendar, cals):
    """B1: límite de la espera operativa = mismo instante del siguiente día hábil del calendario del feed.
    Misma regla que health_monitor.sla_deadline (consenso 2026-10-16); copiada aquí para no importar el monitor."""
    if not since_iso:
        return None
    try:
        t = datetime.fromisoformat(str(since_iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    cal = {"EU": "TARGET"}.get(calendar, calendar)
    d = t.date()
    for _ in range(15):
        d += timedelta(days=1)
        if not cal or SC.is_bd(cals, cal, d):
            break
    return t + timedelta(days=(d - t.date()).days)


# ── fechas de observación de un fichero ─────────────────────────────────────────────────────────────────────────
def _parse_date(s):
    s = (s or "").strip().replace("-", "")[:8]
    if len(s) == 8 and s.isdigit():
        try:
            return date(int(s[:4]), int(s[4:6]), int(s[6:]))
        except ValueError:
            return None
    return None


def obs_dates_from_bytes(data, date_key=""):
    """Conjunto de fechas de observación de un CSV (primera columna) o de un JSON (clave date_key)."""
    if data is None:
        return None
    if date_key:
        import json
        try:
            d = _parse_date(str(json.loads(data.decode("utf-8")).get(date_key, "")))
        except (ValueError, AttributeError):
            return set()
        return {d} if d else set()
    out = set()
    for line in data.decode("utf-8", errors="ignore").splitlines():
        d = _parse_date(line.split(",", 1)[0])
        if d:
            out.add(d)
    return out


def valued_obs_dates_from_bytes(data, date_key=""):
    """Fechas de observación con al menos un valor no vacío (las filas en blanco no cuentan)."""
    if data is None:
        return None
    if date_key:
        return obs_dates_from_bytes(data, date_key)
    out = set()
    for line in data.decode("utf-8", errors="ignore").splitlines():
        parts = line.split(",")
        if len(parts) > 2 and parts[2].strip() == "PROXY":
            continue  # t655u: una fila PROXY (feed_proxy) nunca cuenta como observación fresca
        d = _parse_date(parts[0] if parts else "")
        if d and any(p.strip() for p in parts[1:]):
            out.add(d)
    return out


def complete_obs_dates_from_bytes(data, date_key=""):
    """Fechas cuya fila tiene todos los campos de valor no vacíos. Las filas parciales no cuentan.
    orden Sander 24-nov t360u."""
    if data is None:
        return None
    if date_key:
        return obs_dates_from_bytes(data, date_key)
    out = set()
    for line in data.decode("utf-8", errors="ignore").splitlines():
        if not line or line.lstrip().startswith("#"):
            continue
        parts = line.split(",")
        if len(parts) > 2 and parts[2].strip() == "PROXY":
            continue  # t655u: una fila PROXY nunca cuenta como observación fresca
        d = _parse_date(parts[0] if parts else "")
        vals = parts[1:]
        if d and vals and all(p.strip() for p in vals):
            out.add(d)
    return out


def last_common_session(obs_by_file):
    """Última fecha presente (con valor) en todas las entradas; None si falta alguna o no hay intersección."""
    if not obs_by_file:
        return None
    sets = list(obs_by_file.values())
    if any(not s for s in sets):
        return None
    common = set.intersection(*sets)
    return max(common) if common else None


# ── calendario ───────────────────────────────────────────────────────────────────────────────────────────────────
def _bd(cals, cal, d):
    return SC.is_bd(cals, cal, d)


def _prev_bd(cals, cal, d):
    d -= timedelta(days=1)
    while not _bd(cals, cal, d):
        d -= timedelta(days=1)
    return d


def _release_exceptions():
    """sources/release_exceptions.csv: fechas del calendario oficial que se apartan de la regla general.
    {(rule_id, día nominal): día publicado, o None si ese informe no sale}."""
    global _RELEASE_EXC
    if _RELEASE_EXC is None:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "sources", "release_exceptions.csv")
        _RELEASE_EXC = {}
        if os.path.exists(path):
            with open(path, encoding="utf-8", newline="") as fh:
                for r in csv.DictReader(fh):
                    _RELEASE_EXC[(r["rule_id"], date.fromisoformat(r["nominal"]))] = (
                        date.fromisoformat(r["published"]) if r["published"] else None)
    return _RELEASE_EXC


_RELEASE_EXC = None


def _weekly_release(rule, cals, cal, nominal):
    """Día real de una publicación semanal: excepción oficial, el mismo día, o el siguiente hábil. None = no sale."""
    exc, key = _release_exceptions(), (rule.get("rule_id"), nominal)
    if key in exc:
        return exc[key]
    return nominal if _bd(cals, cal, nominal) else _next_bd(cals, cal, nominal)


def _next_bd(cals, cal, d):
    d += timedelta(days=1)
    while not _bd(cals, cal, d):
        d += timedelta(days=1)
    return d


def _last_bd_on_or_before(cals, cal, d):
    while not _bd(cals, cal, d):
        d -= timedelta(days=1)
    return d


def _local_midnight_utc(d, tz):
    return datetime.combine(d, time(0, 0), tzinfo=ZoneInfo(tz)).astimezone(UTC)


def _at_local(d, hhmm, tz):
    hh, mm = [int(x) for x in hhmm.split(":")]
    return datetime.combine(d, time(hh, mm), tzinfo=ZoneInfo(tz)).astimezone(UTC)


def publications(rule, param, cal, tz, cals, now):
    """Lista de (obs_date, due_utc, exigible_utc) de las publicaciones cuyo due_utc ≤ now, de la más reciente a la
    más antigua (LOOKBACK_BD como máximo). due = empieza a esperarse; exigible = su falta ya es un atraso."""
    model = param["model"]
    pub_local = (rule.get("pub_local") or "").strip()
    g = timedelta(minutes=int(param["g_min"])) if (param.get("g_min") or "").strip() else timedelta(0)
    today_local = now.astimezone(ZoneInfo(tz)).date()
    out = []
    if model == "bd_offset":
        k = int(rule.get("pub_offset_bd") or 0)
        p = _last_bd_on_or_before(cals, cal, today_local + timedelta(days=1))
        while len(out) < LOOKBACK_BD:
            if _bd(cals, cal, p):
                d = p
                for _ in range(k):
                    d = _prev_bd(cals, cal, d)
                if pub_local:
                    due = _at_local(p, pub_local, tz)
                    exig = due + g
                else:
                    due = _local_midnight_utc(p, tz)
                    exig = _local_midnight_utc(p + timedelta(days=1), tz)
                if due <= now:
                    out.append((d, due, exig))
            p -= timedelta(days=1)
        return out
    if model.startswith("weekly_before:") or model == "prev_month_end":
        start = today_local - timedelta(days=400)
        nominal = SC.publication_days(rule, cals, start, today_local + timedelta(days=7))
        pairs = [(p, p) for p in nominal]
        if model.startswith("weekly_before:"):
            # SUPUESTO PROVISIONAL (documentado): una publicación semanal que cae en festivo de su calendario se
            # desplaza al siguiente día hábil (schedule.publication_days no mira festivos en las semanales). La
            # observación exigible sigue anclada al día NOMINAL (p. ej. «datos hasta el miércoles»).
            pairs = [(p, _weekly_release(rule, cals, cal, p)) for p in nominal]
            pairs = [(n, p) for n, p in pairs if p is not None]
        pairs = [(n, p) for n, p in pairs if p <= today_local]
        for n, p in reversed(pairs):
            if model == "prev_month_end":
                d = _last_bd_on_or_before(cals, cal, date(n.year, n.month, 1) - timedelta(days=1))
            else:
                d = _last_bd_on_or_before(cals, cal, n - timedelta(days=int(model.split(":")[1])))
            due = _at_local(p, pub_local, tz) if pub_local else _local_midnight_utc(p, tz)
            exig = due + g if pub_local else _local_midnight_utc(p + timedelta(days=1), tz)
            if due <= now:
                out.append((d, due, exig))
            if len(out) >= LOOKBACK_BD:
                break
        return out
    raise ValueError("modelo sin publicaciones: %s" % model)


def is_publication_day(rule, param, cal, cals, d):
    model = param["model"]
    if model == "bd_offset":
        return _bd(cals, cal, d)
    if model == "prev_month_end":
        return d in SC.publication_days(rule, cals, d, d)
    if model.startswith("weekly_before:"):
        wk = SC.publication_days(rule, cals, d - timedelta(days=7), d)
        return d in {_weekly_release(rule, cals, cal, p) for p in wk}
    return False


def last_final(now):
    """Última pasada FINAL programada (UTC, lunes–viernes) ≤ now."""
    t = datetime(now.year, now.month, now.day, FINAL_CRON[0], FINAL_CRON[1], tzinfo=UTC)
    while t > now or t.weekday() >= 5:
        t -= timedelta(days=1)
        t = t.replace(hour=FINAL_CRON[0], minute=FINAL_CRON[1])
    return t


# ── evaluación de una salida ────────────────────────────────────────────────────────────────────────────────────
def scheduled_queries(rule, passes, since, until):
    """Pasadas ACTIVAS de los grupos de consulta de la regla programadas en [since, until] (cron programado, no la
    ejecución real: GitHub puede retrasarlas; la ejecución real está en el historial de evidencia)."""
    groups = set(filter(None, (rule.get("query_groups") or "").split("|")))
    out = []
    for p in passes or []:
        if p.get("status") == "ACTIVE" and p.get("group") in groups:
            out += [(p["pass_id"], t) for t in SC.pass_times(p, since, until)]
    return sorted(out, key=lambda x: x[1])


def _ts(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def classify_cause(fname, obs, due_first, now, scheduled, runs, downloads, evidence_available):
    """C3-1 · causa del atraso de `obs` a partir de lo EJECUTADO, nunca de un cron programado.
    Niveles separados: consulta programada → intento ejecutado → respuesta/descarga correcta → dato recibido →
    dato publicado o retenido. Devuelve (causa, certeza, detalle)."""
    since = _ts(due_first)
    obs_iso = obs.isoformat()
    ran = [r for r in runs if (r.get("started_utc") or r.get("finished_utc") or "") >= since]
    dls = [r for r in downloads if r.get("ok") and (r.get("query_utc") or "") >= since]
    detail = {"scheduled_passes": [(pid, t.strftime("%Y-%m-%dT%H:%MZ")) for pid, t in scheduled],
              "executed_runs": [{"source": r.get("source"), "run_id": r.get("run_id"), "started_utc": r.get("started_utc"),
                                 "rc": r.get("rc"), "file": (r.get("files") or {}).get(fname)} for r in ran][-5:],
              "downloads": len(dls), "evidence_available": evidence_available}
    # 1) dato recibido pero no publicado: retenido por la fusión, publicación rechazada, o escrito y ausente del repo
    for r in dls:
        if any(o.get("date") == obs_iso and not o.get("accepted") for o in r.get("obs", [])):
            return "RECIBIDA_RETENIDA", "registrada", detail
    for r in reversed(ran):                                  # la ejecución más reciente manda
        f = (r.get("files") or {}).get(fname) or {}
        if not (f.get("src_max") and f["src_max"] >= obs_iso):
            continue
        if f.get("publish_failed"):
            detail["publish_failed"] = f["publish_failed"]   # la descarga fue correcta; falló la subida
            return "DESCARGADA_PUBLICACION_FALLIDA", "registrada", detail
        if f.get("written"):
            # escrito por el descargador pero la observación no está en el repo: commit/push no confirmado
            return "ESCRITA_SIN_CONSTAR_EN_REPO", "registrada", detail
        if f.get("status") in ("HELD", "INVALID", "REGRESSION_BLOCKED") or f.get("held"):
            return "RECIBIDA_RETENIDA", "registrada", detail
    # C3R2-1 · la publicación de la FAMILIA falló sin resultado por fichero (excepción de GitHub, p. ej. 503): el fallo
    # de subida es un hecho registrado; la recepción de ESTA observación no puede acreditarse (ni negarse).
    for r in reversed(ran):
        if r.get("publish_failed_family") and not ((r.get("files") or {}).get(fname) or {}).get("src_max"):
            detail["publish_failed"] = r["publish_failed_family"]
            detail["download_rc"] = r.get("rc")
            detail["receipt"] = "no acreditada: el latido no trae resultado por fichero"
            return "PUBLICACION_FALLIDA", "registrada", detail
    # 2) consulta correcta sin la observación (la fuente aún no la tenía en el endpoint consultado)
    if any((r.get("src_max") or "") < obs_iso for r in dls):
        return "CONSULTADA_SIN_NOVEDAD", "registrada", detail
    for r in ran:
        f = (r.get("files") or {}).get(fname) or {}
        if f.get("src_max") and f["src_max"] < obs_iso and f.get("status") not in ("INVALID", None):
            return "CONSULTADA_SIN_NOVEDAD", "registrada", detail
    # 3) intento ejecutado que falló o se aplazó
    for r in ran:
        bad_req = [q for q in (r.get("requests") or []) if q.get("cls") not in (None, "OK")]
        if (r.get("rc") not in (0, "0", None)) or bad_req or r.get("status") in ("FAILED", "TIMEOUT", "ABORTED", "SKIPPED_NO_TIME"):
            return "EJECUTADA_CON_FALLO", "registrada", detail
    if ran:
        return "EJECUTADA_SIN_DESCARGA_DEL_FICHERO", "registrada", detail
    # 4) nada ejecutado registrado
    if scheduled:
        # cron retrasado u omitido, o evidencia no disponible (reproducción histórica): NO se atribuye a la fuente
        return "PROGRAMADA_SIN_EJECUCION_REGISTRADA", "incierta", detail
    return "SIN_PASADA_PROGRAMADA", "configuracion", detail


def _chf_control_turn(obs, due, now, monthly_available):
    # Turno diario de vps/g8-snb-daily.timer. Se comprueba la entrada antes del arranque.
    turn = due.replace(hour=7, minute=45, second=0, microsecond=0)
    fallback = turn if turn > due else turn + timedelta(days=1)
    available_before_turn = None
    earliest_turn = turn
    while turn <= now:
        available_before_turn = monthly_available(obs, turn - timedelta(microseconds=1))
        if available_before_turn is True:
            if turn == earliest_turn or turn <= fallback:
                return turn, False
            # Un árbol posterior con el cierre no demuestra que faltaba en los turnos sin historial.
            break
        if available_before_turn is False:
            earliest_turn = turn + timedelta(days=1)
        turn += timedelta(days=1)
    # Si Git acredita la llegada después del último turno, se espera al siguiente.
    if available_before_turn is False and monthly_available(obs, now) is True:
        return turn, False
    return max(fallback, earliest_turn), True


def evaluate(output, rule, param, cals, now, have_dates, input_max_at=None, evidence=None, facts=None, passes=None,
             runs=None, evidence_available=True, written_at=None, provenance=None, input_states=None,
             input_shas=None, input_dates=None, input_obs=None, input_meta=None, monthly_available=None):
    """→ dict con el estado del eje A, sus fundamentos y los hechos del eje B.
    have_dates: fechas de observación presentes en la salida (None = fichero ausente).
    input_max_at(file, instant) → fecha máxima de esa entrada en ese instante (o None si no se puede saber).
    evidence: historial de descargas de la salida y de sus entradas ({file: [registros]}).
    runs: ejecuciones REALES registradas de las fuentes de la salida (Actions, g8step, latido del Mac).
    evidence_available: False en reproducciones históricas (no existía el historial): la causa queda incierta.
    written_at: instante de la última escritura publicada de la salida (derivados), o None si se desconoce.
    provenance/input_states/input_shas/input_dates/input_obs/input_meta: procedencia de un derivado (t347u/t364u); opcionales.
    monthly_available(obs, instant): presencia del cierre mensual para el control CHF. Devuelve None si falta el historial.
    None como instante consulta el árbol evaluado."""
    model = param["model"]
    cal = output.get("calendar") or rule.get("calendar") or ""
    tz = output.get("timezone") or rule.get("timezone") or "UTC"
    res = {"file": output["file"], "rule_id": rule["rule_id"], "model": model, "calendar": cal, "timezone": tz,
           "basis": rule.get("status", ""), "g_min": param.get("g_min") or None, "g_status": param.get("g_status"),
           "have_max": None, "expected_obs": None, "missing": [], "flags": [], "facts": facts or {}}
    if have_dates is not None and have_dates:
        res["have_max"] = max(have_dates).isoformat()
    if model == "not_monitored":
        res.update(state="NOT_MONITORED", reason=param.get("g_basis", ""))
        return res
    pubs = control_turn = None
    if rule["rule_id"] == "CHF_CURVE_MONTH_END" and monthly_available is not None:
        pubs = publications(rule, param, cal, tz, cals, now)
        obs, due, nominal_deadline = pubs[0]
        if obs not in (have_dates or ()):
            res.update(expected_obs=obs.isoformat(), due_obs=obs.isoformat(), due_since=_ts(due))
            if not monthly_available(obs, None):
                # SLA B1: un día hábil CH adicional desde la exigibilidad nominal.
                # Un nuevo mes no reinicia la espera de un control que ya venía atrasado.
                if have_dates:
                    last_control = max(have_dates)
                    nominal_deadline = min((ex for d, _, ex in pubs if d > last_control),
                                           default=nominal_deadline)
                input_deadline = sla_deadline(_ts(nominal_deadline), cal, cals)
                res["overdue_at"] = _ts(input_deadline)
                if now < input_deadline:
                    res.update(state="DUE", reason="Espera el cierre mensual de rendeiduebd")
                else:
                    res.update(state="OVERDUE", reason="SLA agotado: falta el cierre mensual de rendeiduebd",
                               missing=[obs.isoformat()], overdue_since=_ts(input_deadline),
                               cause="INSUMO_MENSUAL_ATRASADO", cause_certainty="configuracion",
                               flags=["CAUSA_INSUMO_MENSUAL_ATRASADO"])
                    if rule.get("status") != "OFICIAL_GENERAL":
                        res["flags"].append("RULE_PROVISIONAL")
                return res
            control_turn, used_fallback = _chf_control_turn(obs, due, now, monthly_available)
            # El timer admite 1 min de retraso y el servicio tiene 10 min de timeout.
            # Se reservan 30 min en total para ejecución, publicación y visibilidad en el monitor.
            deadline = control_turn + timedelta(minutes=30)
            if used_fallback:
                res["reason"] = "Historial de llegada sin confirmar; plazo desde el primer turno de SNB1A tras la publicación nominal"
            if now < deadline:
                res.update(state="DUE", overdue_at=_ts(deadline))
                if not used_fallback:
                    res["reason"] = "Espera el primer turno de SNB1A con el cierre mensual y su margen"
                return res
    if have_dates is None and control_turn is None:
        res.update(state="NO_OBS_DATE", reason="fichero ausente")
        return res
    if not have_dates and control_turn is None:
        res.update(state="NO_OBS_DATE", reason="sin fecha de observación legible")
        return res
    have_max = max(have_dates or (), default=date.min)
    if model in ("event", "none"):
        res.update(state="UNKNOWN_SCHEDULE", reason=param.get("g_basis", ""),
                   age_days=(now.date() - have_max).days)
        return res
    if model == "derived":
        return _evaluate_derived(res, output, param, now, have_max, input_max_at, evidence, written_at,
                                 provenance=provenance, input_states=input_states, input_shas=input_shas,
                                 input_dates=input_dates, input_obs=input_obs, have_dates=have_dates,
                                 cals=cals, input_meta=input_meta)

    if control_turn is not None:
        pubs = [(obs, control_turn, deadline)]
    elif pubs is None:
        pubs = publications(rule, param, cal, tz, cals, now)
    exigible = [(d, due, ex) for d, due, ex in pubs if ex <= now]
    pending = [(d, due, ex) for d, due, ex in pubs if ex > now]
    missing = [d for d, _, _ in exigible if control_turn is not None or d > have_max]
    res["expected_obs"] = exigible[0][0].isoformat() if exigible else None
    res["missing"] = sorted({d.isoformat() for d in missing})
    if len(set(missing)) >= 2:
        state = "STALE"
    elif missing:
        state = "OVERDUE"
    elif pending and pending[0][0] > have_max:
        state = "DUE" if (rule.get("pub_local") or "").strip() else "PENDING_TIME_UNKNOWN"
        res["due_obs"] = pending[0][0].isoformat()
        res["due_since"] = pending[0][1].strftime("%Y-%m-%dT%H:%M:%SZ")
        res["overdue_at"] = pending[0][2].strftime("%Y-%m-%dT%H:%M:%SZ")
    else:
        today_local = now.astimezone(ZoneInfo(tz)).date()
        state = "CURRENT" if is_publication_day(rule, param, cal, cals, today_local) else "NO_PUBLICATION"
    if missing:
        first = min(missing)
        res["overdue_since"] = min(ex for d, _, ex in exigible if d == first).strftime("%Y-%m-%dT%H:%M:%SZ")
        due_first = min(due for d, due, _ in exigible if d == first)
        sq = [("snb1a", control_turn)] if control_turn else scheduled_queries(rule, passes, due_first, now)
        cause, certainty, detail = classify_cause(output["file"], first, due_first, now, sq, runs or [],
                                                  (evidence or {}).get(output["file"], []), evidence_available)
        res.update(cause=cause, cause_certainty=certainty, cause_detail=detail)
        res["flags"].append("CAUSA_" + cause)
        if not evidence_available:
            res["flags"].append("EVIDENCIA_NO_DISPONIBLE")
    res["state"] = state
    if (rule.get("status") or "") != "OFICIAL_GENERAL" and state in LATE_STATES:
        res["flags"].append("RULE_PROVISIONAL")          # atraso según una regla no oficial: no «demostrado»
    return res


def _resolve_by_ranges(cand, f, accepted, when, single=False):
    """Cierra candidatas RETENIDAS de la entrada f con rangos ACEPTADOS posteriores ([(desde, hasta[, "?"])]). Solo un
    rango sin huecos (gapless, C3R3-1) demuestra que cada fecha entre sus extremos se descargó y se aceptó; los
    marcados "?" (sin continuidad garantizada o aceptación desconocida) solo pueden dejar la candidata INCIERTA.
    · candidata individual (fecha) dentro de un rango aceptado → SUSTITUIDA_SIN_VERSION (se aceptó una versión de esa
      fecha; cuál, no consta) — con aceptación desconocida → INCIERTA;
    · candidata por rango cubierta POR COMPLETO por rangos aceptados → CONFIRMADA_O_SUSTITUIDA_SIN_VERSION; cubierta
      solo en parte, o por rangos de aceptación desconocida → INCIERTA (nunca «activa» sin evidencia).
    Un registro individual (single) no cierra rangos enteros: solo los vuelve INCIERTA si los toca."""
    if not accepted:
        return
    for k, c in cand.items():
        if c["status"] != "RETENIDA" or c.get("file") != f:
            continue
        if k[0] == "rango":
            lo, hi = k[2], k[3]
            touching = [a for a in accepted if a[0] <= hi and a[1] >= lo]
            if not touching:
                continue
            sure = [a for a in touching if len(a) == 2]
            covered = (not single) and _covers(sure, lo, hi) and len(sure) == len(touching)
            c.update(status="CONFIRMADA_O_SUSTITUIDA_SIN_VERSION" if covered else "INCIERTA", resolved_utc=when)
        elif k[0] == f:
            d = k[1]
            hit = [a for a in accepted if a[0] <= d <= a[1]]
            if hit and not single:
                c.update(status="SUSTITUIDA_SIN_VERSION" if all(len(a) == 2 for a in hit) else "INCIERTA",
                         resolved_utc=when)


def _covers(ranges, lo, hi):
    """¿Hay un rango aceptado [a, b] que contenga entero [lo, hi]? Si la cobertura se reparte entre varios rangos, no
    puede demostrarse sin las fechas de la serie (los huecos no constan): el llamador lo trata como INCIERTA."""
    return any(a <= lo and b >= hi for a, b in ranges)


def _as_date(v):
    if v is None or v == "":
        return None
    if isinstance(v, date) and not isinstance(v, datetime):
        return v
    if isinstance(v, datetime):
        return v.date()
    return _parse_date(str(v))


def _parse_utc(s):
    if not s:
        return None
    s = str(s).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        try:
            dt = datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=UTC)
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


# peor estado de las entradas (más alto = peor). CURRENT y NO_PUBLICATION empatan como sanos.
_STATE_RANK = {
    "ERROR": 90, "FINAL_MISSING": 85, "MISSING": 85,
    "STALE": 80, "OVERDUE": 70, "BEHIND_INPUTS": 65,
    "INPUT_REVISED": 60, "INPUT_REVISION_UNRESOLVED": 55,
    "DUE": 40, "PENDING_TIME_UNKNOWN": 35,
    "UNKNOWN_SCHEDULE": 30, "NO_OBS_DATE": 25,
    "CURRENT": 0, "NO_PUBLICATION": 0,
}


def worst_input_state(states):
    """Peor estado de una colección; ignora NOT_MONITORED. None si no hay votantes."""
    voters = [s for s in states if s and s != "NOT_MONITORED"]
    if not voters:
        return None
    worst = max(voters, key=lambda s: _STATE_RANK.get(s, 30))
    if _STATE_RANK.get(worst, 30) == 0:
        return "NO_PUBLICATION" if all(s == "NO_PUBLICATION" for s in voters) else "CURRENT"
    return worst


def _provenance_complete(provenance, inputs):
    """Procedencia usable: generated_utc parseable y sha+fecha de cada entrada declarada."""
    if not provenance or not inputs:
        return False
    if _parse_utc(provenance.get("generated_utc")) is None:
        return False
    recs = provenance.get("inputs") or {}
    for f in inputs:
        item = recs.get(f)
        if not item or not item.get("sha") or not item.get("date"):
            return False
    return True


def _input_is_newer(provenance, inputs, input_shas, input_dates, input_max_at, now):
    """True si alguna entrada actual es más nueva que la procedencia (sha o fecha)."""
    recs = (provenance or {}).get("inputs") or {}
    for f in inputs:
        rec = recs.get(f) or {}
        cur_sha = (input_shas or {}).get(f)
        if cur_sha and rec.get("sha") and cur_sha != rec["sha"]:
            return True, f, rec.get("date")
        stored = _as_date(rec.get("date"))
        cur_d = _as_date((input_dates or {}).get(f))
        if cur_d and stored and cur_d > stored:
            return True, f, cur_d.isoformat()
        if input_max_at is not None:
            m = input_max_at(f, now)
            if m and stored and m > stored:
                return True, f, m.isoformat()
    return False, None, None


def _derived_dated_max(have_max, have_dates, input_obs):
    """Última fila con todas las entradas motoras y el valor completos (t360u/t364u)."""
    dates = set(have_dates) if have_dates else ({have_max} if have_max else set())
    if input_obs:
        common = last_common_session(input_obs)
        if common is not None:
            inter = set.intersection(*input_obs.values())
            dates = (dates & inter) if dates else inter
    return max(dates) if dates else have_max


def _apply_derived_date(res, have_max, have_dates, input_obs):
    dated = _derived_dated_max(have_max, have_dates, input_obs)
    if dated is not None:
        have_max = dated
        res["have_max"] = dated.isoformat()
    common = last_common_session(input_obs) if input_obs is not None else None
    if common is not None:
        res["last_common_session"] = common.isoformat()
        res.setdefault("expected_obs", common.isoformat())
    return have_max


def _operational_state(state, meta, now, cals):
    """F3 → voto operativo (t364u c): OVERDUE dentro de la gracia B1 vota DUE (PENDING), no OVERDUE."""
    if state == "OVERDUE" and (meta or {}).get("cause") == "SIN_PASADA_PROGRAMADA" and now is not None:
        deadline = sla_deadline((meta or {}).get("overdue_since"), (meta or {}).get("calendar") or "", cals)
        if deadline is None or now < deadline:
            return "DUE"
    return state


def _worst_input_voters(inputs, input_states, input_meta=None, now=None, cals=None):
    voters = {}
    for f, st in (input_states or {}).items():
        if f not in inputs or f == "AUD_NOWCAST.csv":
            continue
        voters[f] = _operational_state(st, (input_meta or {}).get(f), now, cals)
    worst = worst_input_state(voters.values()) if voters else None
    return voters, worst


_CAUSE_CERTAINTY = {
    "SIN_PASADA_PROGRAMADA": "configuracion",
    "PROGRAMADA_SIN_EJECUCION_REGISTRADA": "incierta",
}


def _attach_inherited_late(res, voters, input_meta):
    """Si el derivado hereda OVERDUE/STALE, copia causa, certeza y missing de las entradas votantes (C3-1)."""
    if res.get("state") not in ("OVERDUE", "STALE"):
        return
    for f, st in (voters or {}).items():
        if st not in ("OVERDUE", "STALE"):
            continue
        meta = (input_meta or {}).get(f) or {}
        if not res.get("cause") and meta.get("cause"):
            res["cause"] = meta["cause"]
        if not res.get("overdue_since") and meta.get("overdue_since"):
            res["overdue_since"] = meta["overdue_since"]
        if not res.get("missing"):
            miss = list(meta.get("missing") or [])
            if not miss and meta.get("expected_obs"):
                miss = [meta["expected_obs"]]
            if miss:
                res["missing"] = miss
        if not res.get("cause_certainty"):
            res["cause_certainty"] = meta.get("cause_certainty") or _CAUSE_CERTAINTY.get(res.get("cause") or "")
        if not res.get("cause_detail") and meta.get("cause_detail"):
            res["cause_detail"] = meta["cause_detail"]
        if res.get("cause") and res.get("missing") and res.get("cause_certainty"):
            break


def _finish_derived_state(res, output, inputs, input_states, behind=False, behind_missing=None,
                          input_meta=None, now=None, cals=None):
    """Estado = peor operativo de las entradas; BEHIND_INPUTS si no cubre la sesión de las motoras (t360u/t364u)."""
    if output.get("rule_id") == "AUD_NOWCAST":
        return res
    voters, worst = _worst_input_voters(inputs, input_states, input_meta=input_meta, now=now, cals=cals)
    cands = []
    if behind:
        cands.append("BEHIND_INPUTS")
    if worst is not None:
        cands.append(worst)
        res["input_states"] = voters
    if cands:
        res["state"] = worst_input_state(cands)
        if res["state"] == "BEHIND_INPUTS" and behind_missing:
            res["missing"] = behind_missing
        _attach_inherited_late(res, voters, input_meta)
    return res


def _evaluate_derived(res, output, param, now, have_max, input_max_at, evidence, written_at=None,
                      provenance=None, input_states=None, input_shas=None, input_dates=None, input_obs=None,
                      have_dates=None, cals=None, input_meta=None):
    inputs = [x for x in (output.get("inputs") or "").split(";") if x]
    drivers = [x for x in (output.get("drivers") or "").split(";") if x] or inputs
    if output.get("external_inputs"):
        res["flags"].append("EXTERNAL_INPUTS_UNVERSIONED")
    # AUD_NOWCAST sigue EST y no vota: se evalúa por el camino legado (t347u).
    apply_t360u = output.get("rule_id") != "AUD_NOWCAST"
    if apply_t360u:
        date_obs = input_obs
        if input_obs is not None:
            date_obs = {f: input_obs[f] for f in drivers if f in input_obs} or input_obs
        have_max = _apply_derived_date(res, have_max, have_dates, date_obs)
    use_legacy = (output.get("rule_id") == "AUD_NOWCAST") or not _provenance_complete(provenance, inputs)
    if use_legacy:
        res["flags"].append("INPUT_VERSION_UNKNOWN")         # no guarda procedencia (o no vota)
        if not inputs or input_max_at is None:
            res.update(state="UNKNOWN_SCHEDULE", reason="derivado sin entradas del repo evaluables")
            if apply_t360u:
                _finish_derived_state(res, output, inputs, input_states, input_meta=input_meta, now=now, cals=cals)
            return res
        g = timedelta(minutes=int(param["g_min"])) if (param.get("g_min") or "").strip() else None
        if g is None:
            # sin hora exigible documentada (METALS): solo se compara con las entradas actuales, sin OVERDUE
            cur = [input_max_at(f, now) for f in inputs]
            res["inputs_max"] = {f: (d.isoformat() if d else None) for f, d in zip(inputs, cur)}
            known = [d for d in cur if d]
            res.update(state="UNKNOWN_SCHEDULE", reason="derivado sin hora exigible documentada",
                       covers_inputs=bool(known) and have_max >= min(known))
            if apply_t360u:
                _finish_derived_state(res, output, inputs, input_states, input_meta=input_meta, now=now, cals=cals)
            return res
        drivers = [x for x in (output.get("drivers") or "").split(";") if x] or inputs
        fin = last_final(now)
        ref = fin if fin + g <= now else last_final(fin - timedelta(minutes=1))
        at_ref = [input_max_at(f, ref) for f in drivers]      # la fecha exigible la marcan las entradas «motoras»
        res["inputs_max_at_final"] = {f: (d.isoformat() if d else None) for f, d in zip(drivers, at_ref)}
        res["final_ref"] = ref.strftime("%Y-%m-%dT%H:%M:%SZ")
        if any(d is None for d in at_ref):
            res["flags"].append("INPUT_TIMING_UNKNOWN")
        known = [d for d in at_ref if d]
        if not known:
            res.update(state="UNKNOWN_SCHEDULE", reason="fechas de las entradas desconocidas")
            if apply_t360u:
                _finish_derived_state(res, output, inputs, input_states, input_meta=input_meta, now=now, cals=cals)
            return res
        # 24-dic-2026: una entrada que llega ANTES de lo que exige su calendario (letras de EE. UU. por el Tesoro, T+0) no
        # hace tarde al derivado, cuyos otros plazos (FRED 5Y/10Y) salen un día después. Se exige lo exigible, no lo adelantado.
        for i, f in enumerate(drivers):
            exp = _as_date(((input_meta or {}).get(f) or {}).get("expected_obs"))
            if at_ref[i] and exp and exp < at_ref[i]:
                at_ref[i] = exp
        need = min(d for d in at_ref if d)
        res["expected_obs"] = need.isoformat()
        if have_max >= need:
            res["state"] = "CURRENT"
        else:
            res["state"] = "BEHIND_INPUTS"
            res["missing"] = [need.isoformat()]
        if apply_t360u:
            _finish_derived_state(res, output, inputs, input_states,
                                  behind=have_max < need, behind_missing=[need.isoformat()],
                                  input_meta=input_meta, now=now, cals=cals)
    else:
        # procedencia completa: peor estado y última sesión común SOLO si se generó después
        # de su entrada más reciente (t347u, orden expresa Sander 23-nov: derivadas con procedencia).
        res["generated_utc"] = provenance.get("generated_utc")
        res["input_provenance"] = {f: dict(provenance["inputs"][f]) for f in inputs}
        common = last_common_session(input_obs) if input_obs is not None else None
        if common is None and input_dates:
            # aproximación: si no hay conjuntos de fechas, la sesión común no puede superar el mínimo
            known_d = [_as_date(input_dates.get(f)) for f in inputs]
            if all(known_d):
                common = min(known_d)
        if common is None:
            stored = [_as_date(provenance["inputs"][f]["date"]) for f in inputs]
            if all(stored):
                common = min(stored)
        if common is not None:
            res["expected_obs"] = common.isoformat()
            res["last_common_session"] = common.isoformat()
        newer, which, new_date = _input_is_newer(provenance, inputs, input_shas, input_dates, input_max_at, now)
        if newer:
            res["state"] = "BEHIND_INPUTS"
            res["reason"] = "entrada más nueva que la procedencia"
            res["missing"] = [new_date or (common.isoformat() if common else "")]
            if which:
                res["newer_input"] = which
        else:
            # generado después de la entrada más reciente (sha y fecha coinciden con lo guardado)
            voters, worst = _worst_input_voters(inputs, input_states, input_meta=input_meta, now=now, cals=cals)
            if worst is not None:
                res["state"] = worst
                res["input_states"] = voters
                _attach_inherited_late(res, voters, input_meta)
            elif common is not None and have_max >= common:
                res["state"] = "CURRENT"
            elif common is not None:
                res["state"] = "BEHIND_INPUTS"
                res["missing"] = [common.isoformat()]
            else:
                res.update(state="UNKNOWN_SCHEDULE", reason="sin sesión común de las entradas")
    # C3-3 · revisiones de las entradas: observada ≠ aceptada ≠ publicada ≠ consumida por el derivado
    ev = evidence or {}
    if written_at is None:                               # sin git: última escritura registrada de la propia salida
        w = [r.get("query_utc") for r in ev.get(output["file"], []) if r.get("wrote") and r.get("query_utc")]
        if w:
            written_at = datetime.strptime(max(w), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
            res["written_at_source"] = "evidencia de la salida"
    res["written_at"] = _ts(written_at) if written_at else None
    # estado VIGENTE por (entrada, fecha, versión): una candidata retenida deja de estar activa cuando una descarga
    # posterior acepta esa versión (confirmada) u otra versión de la misma fecha (sustituida). El historial se conserva.
    published, cand, history = [], {}, []
    for f in inputs:
        for r in sorted(ev.get(f, []), key=lambda x: x.get("query_utc", "")):
            when = r.get("query_utc", "")
            if r.get("obs_complete") is False:
                # C3R2-2 · rangos compactados, tratados como RANGOS (no como fechas). Cada rango declara si sus
                # revisiones se aceptaron; los registros antiguos sin ese dato quedan como «desconocido».
                acc_ranges = []
                for rg in r.get("obs_ranges", []):
                    if rg["kind"] != "revision" or rg["from"] > have_max.isoformat():
                        continue
                    acc = rg.get("accepted")
                    if acc is None:
                        acc = None if r.get("wrote") else False
                    item = {"file": f, "dates": [rg["from"], rg["to"]], "seen_utc": when, "complete": False}
                    if acc is True and rg.get("gapless"):
                        published.append(item)
                        acc_ranges.append((rg["from"], rg["to"]))
                    elif acc is True:
                        # C3R3-1: rango aceptado SIN garantía de continuidad (formato anterior): una fecha entre sus
                        # extremos pudo no estar en la descarga → no cierra nada, solo deja incertidumbre
                        published.append(dict(item, gapless=False))
                        acc_ranges.append((rg["from"], rg["to"], "?"))
                    elif acc is None:
                        published.append(dict(item, accepted="desconocido"))
                        acc_ranges.append((rg["from"], rg["to"], "?"))
                    else:
                        cand[("rango", f, rg["from"], rg["to"], when)] = dict(item, status="RETENIDA")
                _resolve_by_ranges(cand, f, acc_ranges, when)
                continue
            for o in r.get("obs", []):
                if o.get("kind") != "revision" or o.get("date", "9999") > have_max.isoformat():
                    continue
                key = (f, o["date"], o.get("version"))
                item = {"file": f, "date": o["date"], "version": o.get("version"), "seen_utc": when}
                if r.get("wrote") and o.get("accepted"):
                    published.append(item)
                    for k, c in cand.items():
                        if k[0] == f and k[1] == o["date"] and c["status"] == "RETENIDA":
                            c.update(status="CONFIRMADA" if k == key else "SUSTITUIDA", resolved_utc=when)
                    _resolve_by_ranges(cand, f, [(o["date"], o["date"])], when, single=True)
                elif key not in cand or cand[key]["status"] != "RETENIDA":
                    cand[key] = dict(item, status="RETENIDA")
    held = [c for c in cand.values() if c["status"] == "RETENIDA"]
    uncertain = [c for c in cand.values() if c["status"] == "INCIERTA"]
    history = [c for c in cand.values() if c["status"] not in ("RETENIDA", "INCIERTA")]
    if uncertain:
        # la evidencia no permite decidir si siguen vigentes: se dice, sin afirmar una retención activa
        res["flags"].append("INPUT_REVISION_HELD_UNCERTAIN")
        res["uncertain_input_revisions"] = uncertain[-20:]
    if history:
        res["input_revision_history"] = history[-20:]     # sucesos resueltos: se conservan, no están activos
    if held:
        res["flags"].append("INPUT_REVISION_HELD")        # candidata visible: NO cambió la entrada publicada
        res["held_input_revisions"] = held[-20:]
    if any(x.get("complete") is False for x in published + held):
        res["flags"].append("EVIDENCE_INCOMPLETE")
    if published:
        if written_at is None:
            after, order = published, "desconocido"
        else:
            after = [x for x in published if x["seen_utc"] > _ts(written_at)]
            order = "posterior"
        if after:
            res["published_input_revisions"] = after[-20:]
            res["revision_order"] = order
            if res["state"] == "CURRENT":
                # nunca «al día»: una entrada publicada cambió después (o no se sabe si antes) de calcular la salida
                res["state"] = "INPUT_REVISED" if order == "posterior" else "INPUT_REVISION_UNRESOLVED"
            res["flags"].append("INPUTS_REVISED_AFTER" if order == "posterior" else "INPUT_REVISION_ORDER_UNKNOWN")
        else:
            res["revisions_consumed"] = len(published)   # la salida se recalculó después: estado cerrado
    return res


# ── evidencia: intervalo de disponibilidad observado ───────────────────────────────────────────────────────────
def availability(records, obs_date, version=None):
    """C3-4 · intervalo de disponibilidad OBSERVADO en el endpoint consultado para (fecha, versión):
    (última consulta correcta en la que la fecha no estaba o tenía OTRA versión, primera consulta correcta con esa
    versión]. version=None → la versión más reciente vista de esa fecha. Devuelve también todos los episodios
    (una versión puede volver). Las consultas fallidas no fijan extremos; un extremo desconocido queda en None.
    La versión presente en una consulta sin cambios (NOOP) es la publicada en ese momento: se conoce desde la
    primera observación registrada o, hacia atrás, por la versión previa que declara la primera revisión."""
    recs = sorted((r for r in records if r.get("ok")), key=lambda x: x.get("query_utc", ""))
    limitation = None
    seen = []                                           # [(query_utc, versión presente o None si ausente/desconocida)]
    published = None                                    # versión publicada de la fecha tras cada consulta
    pending_unknown = []
    for r in recs:
        if r.get("obs_complete") is False and any(rg["from"] <= obs_date <= rg["to"] for rg in r.get("obs_ranges", [])):
            limitation = "evidencia sin versión por fecha en %s (%s)" % (r.get("query_utc"), r.get("obs_limitation", ""))
            seen.append((r["query_utc"], "?"))
            cover = [rg for rg in r.get("obs_ranges", []) if rg["from"] <= obs_date <= rg["to"]]
            if r.get("wrote") and any(rg.get("accepted") is not False for rg in cover):
                # C3R1-3: una revisión compactada publicada pudo cambiar la versión: la anterior deja de ser conocida
                # hasta que una revisión individual posterior declare su versión previa
                published = None
                pending_unknown = []
            continue
        entry = next((o for o in r.get("obs", []) if o.get("date") == obs_date), None)
        if (r.get("src_max") or "") < obs_date and entry is None:
            seen.append((r["query_utc"], None))         # la fecha aún no estaba en la descarga
            continue
        if entry is not None:
            if entry.get("kind") == "revision" and published is None and entry.get("previous_version"):
                for k in pending_unknown:               # la versión previa declarada resuelve las NOOP anteriores
                    seen[k] = (seen[k][0], entry["previous_version"])
                pending_unknown = []
            seen.append((r["query_utc"], entry.get("version")))
            if r.get("wrote") and entry.get("accepted"):
                published = entry.get("version")
        else:
            # NOOP: la descarga coincidía con lo publicado; "~" = presente con versión aún desconocida
            seen.append((r["query_utc"], published or "~"))
            if published is None:
                pending_unknown.append(len(seen) - 1)
    episodes = []
    prev = ("__start__", None)
    for q, v in seen:
        if v not in (None, "?") and v != prev[1]:
            lower = prev[0] if prev[0] != "__start__" and prev[1] != "?" else None
            episodes.append({"version": None if v == "~" else v, "lower_bound": lower, "upper_bound": q,
                             "version_known": v != "~"})
        prev = (q, v)
    target = version or (episodes[-1]["version"] if episodes else None)
    mine = [e for e in episodes if e["version"] == target] if (version or not episodes) else episodes[-1:]
    ep = mine[-1] if mine else {"version": target, "lower_bound": None, "upper_bound": None}
    if ep.get("version_known") is False and limitation is None:
        limitation = "versión de la fecha desconocida en ese episodio (registro sin versión por fecha)"
    return {"obs_date": obs_date, "version": target, "lower_bound": ep["lower_bound"], "upper_bound": ep["upper_bound"],
            "episodes": episodes, "limitation": limitation,
            "scope": "endpoint consultado; no demuestra la publicación en otros sistemas del proveedor"}
