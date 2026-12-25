/* =============================================================================
   G8 MACRO PIPELINE — Data Loader v5 (POLICY + ACM)
   v5 changes:
   - POLICY_FEEDS catalog (GB/JP/CH/AU) loaded for new Section 05
   - ACM_FEED for new Section 06 (USD 10Y term premium, NY Fed)
   - loadAllPolicy() and loadACM() orchestration functions
   - Public API exposes new catalogs for charts.js v5
   v4 baseline preserved:
   - XCCY_MIN_OBS=5, forward-fill, CH_POLICY as SARON proxy in XCCY
   ============================================================================= */

(function (global) {
    'use strict';

    const REPO_RAW_BASE = 'https://raw.githubusercontent.com/sanderdayan1982/g8-macro-pipeline/main/data';

    // ─────────────────────────────────────────────────────────────────────────
    // CATALOGS
    // ─────────────────────────────────────────────────────────────────────────

    const RFR_FEEDS = {
        estr:  { file: 'ESTR.csv',         ccy: 'EUR', source: 'ECB',         label: 'ESTR'         },
        sonia: { file: 'SONIA.csv',        ccy: 'GBP', source: 'BoE',         label: 'SONIA'        },
        aonia: { file: 'AONIA.csv',        ccy: 'AUD', source: 'RBA',         label: 'AONIA'        },
        tona:  { file: 'TONA.csv',         ccy: 'JPY', source: 'BoJ',         label: 'TONA'         },
        corra: { file: 'CORRA.csv',        ccy: 'CAD', source: 'BoC',         label: 'CORRA'        },
        ocr:   { file: 'NZD_OCR.csv',      ccy: 'NZD', source: 'BIS/RBNZ',    label: 'NZD OCR', eventDriven: true },
        sofr:  { file: 'SOFR.csv',         ccy: 'USD', source: 'FRED/NY Fed', label: 'SOFR'         },
        // v4: CHF proxy — BIS publishes SNB Policy Rate (SARON ≈ Policy ± 5-10bps)
        // Documented caveat: NOT real SARON, used only for XCCY proxy basis
        chpol: { file: 'CH_POLICY.csv',    ccy: 'CHF', source: 'BIS/SNB',     label: 'SNB Policy (SARON proxy)', isProxy: true }
    };

    const BILLS_CATALOG = {
        us:  { ccy: 'USD', source: 'FRED',           label: 'US Treasuries',     tenors: ['3M', '6M', '1Y', '2Y'], filePrefix: 'US'         },
        eur: { ccy: 'EUR', source: 'ECB AAA Curve',  label: 'EUR AAA Curve',     tenors: ['3M', '6M', '1Y', '2Y', '5Y', '10Y']             },
        gbp: { ccy: 'GBP', source: 'BoE',            label: 'UK Gilts',          tenors: ['6M', '1Y', '2Y', '5Y', '10Y']                   },
        jpy: { ccy: 'JPY', source: 'MoF Japan',      label: 'JGB',               tenors: ['1Y', '2Y', '3Y', '5Y', '10Y', '20Y']            },
        aud: { ccy: 'AUD', source: 'RBA F1',         label: 'AGS',               tenors: ['1M', '3M', '6M']                                },
        cad: { ccy: 'CAD', source: 'BoC Valet',      label: 'GoC Bills',         tenors: ['3M', '6M', '1Y']                                },
        // v5.6: CHF/NZD curves come from the Mac local fetch (SNB rendeiduebd / RBNZ B2), Date,Value files.
        // The manual CHF_BILL_* / NZD_BILL_3M/6M/1Y CSVs (May-2026, dead) were removed from the repo.
        // v5.7: the SNB publishes the daily curve once a month → monthly freshness class (was judged
        // as a daily feed: permanent false FAIL mid-month; the daily 10Y RSS leg is monitored in §05).
        chf: { ccy: 'CHF', cls: 'monthly', source: 'SNB rendeiduebd (Mac fetch)', label: 'CHF Confederation spot (monthly)', tenors: ['1Y', '2Y', '5Y', '10Y'],
               files: { '1Y': 'CHF_SPOT_1Y.csv', '2Y': 'CHF_SPOT_2Y.csv', '5Y': 'CHF_SPOT_5Y.csv', '10Y': 'CHF_SPOT_10Y.csv' } },
        nzd: { ccy: 'NZD', source: 'RBNZ B2 (Mac fetch)',        label: 'NZ Govt Bonds',          tenors: ['90D', '1Y', '2Y', '5Y', '10Y'],
               files: { '90D': 'NZD_BILL_90D.csv', '1Y': 'NZD_BOND_1Y.csv', '2Y': 'NZD_BOND_2Y.csv', '5Y': 'NZD_BOND_5Y.csv', '10Y': 'NZD_BOND_10Y.csv' } }
    };

    // v5: Policy rates catalog. v5.2 (audit 2026-09): the panel is now G8-complete —
    // Fed IORB, ECB DFR and BoC target are the same administered rates the pipeline
    // already fetches for §02 (FLOOR_*.csv); RBNZ OCR from NZD_OCR.csv.
    const POLICY_FEEDS = {
        us_policy: { file: 'FLOOR_USD.csv', ccy: 'USD', source: 'FRED IORB', label: 'Fed IORB'                 },
        eu_policy: { file: 'FLOOR_EUR.csv', ccy: 'EUR', source: 'ECB',       label: 'ECB Deposit Facility Rate' },
        gb_policy: { file: 'GB_POLICY.csv', ccy: 'GBP', source: 'BIS/BoE', label: 'BoE Bank Rate'           },
        jp_policy: { file: 'JP_POLICY.csv', ccy: 'JPY', source: 'BIS/BoJ', label: 'BoJ Policy Balance Rate' },
        ch_policy: { file: 'CH_POLICY.csv', ccy: 'CHF', source: 'BIS/SNB', label: 'SNB Policy Rate'         },
        au_policy: { file: 'AU_POLICY.csv', ccy: 'AUD', source: 'BIS/RBA', label: 'RBA Cash Rate Target'    },
        ca_policy: { file: 'FLOOR_CAD.csv', ccy: 'CAD', source: 'BoC Valet', label: 'BoC Target Rate'         },
        nz_policy: { file: 'NZD_OCR.csv',   ccy: 'NZD', source: 'BIS/RBNZ',  label: 'RBNZ OCR'                }
    };

    // v6: ACM Term Premium catalog — own K=5 engine, 7 G8 currencies (monthly).
    // CSVs: cols DATE(YYYYMMDD),Y10_FIT,RNY10,TP10 in percentage points.
    const ACM_FEED = {
        usd: { file: 'ACM_G8_USD.csv', ccy: 'USD', source: 'G8 ACM K=5', label: 'USD ACM 10Y TP' },
        eur: { file: 'ACM_G8_EUR.csv', ccy: 'EUR', source: 'G8 ACM K=5', label: 'EUR ACM 10Y TP' },
        gbp: { file: 'ACM_G8_GBP.csv', ccy: 'GBP', source: 'G8 ACM K=5', label: 'GBP ACM 10Y TP' },
        chf: { file: 'ACM_G8_CHF.csv', ccy: 'CHF', source: 'G8 ACM K=5', label: 'CHF ACM 10Y TP' },
        aud: { file: 'ACM_G8_AUD.csv', ccy: 'AUD', source: 'G8 ACM K=5', label: 'AUD ACM 10Y TP' },
        cad: { file: 'ACM_G8_CAD.csv', ccy: 'CAD', source: 'G8 ACM K=5', label: 'CAD ACM 10Y TP' },
        jpy: { file: 'ACM_G8_JPY.csv', ccy: 'JPY', source: 'G8 ACM K=5', label: 'JPY ACM 10Y TP' },
        // v5.3: NZD has no zero curve → TP proxy materialised by scripts/nzd_tp_synth.py (AUD-anchored, frozen β=0.4)
        // v5.4: label resolved at load time from the file's QUALITY column (SYNTH proxy vs real ACM K=3)
        nzd: { file: 'ACM_G8_NZD.csv', ccy: 'NZD', source: 'G8 ACM K=3 (B2) / SYNTH fallback', label: 'NZD 10Y TP' }
    };

    function billFile(ccyKey, tenor) {
        const cfg = BILLS_CATALOG[ccyKey];
        if (cfg.files && cfg.files[tenor]) return cfg.files[tenor];   // v5.6: explicit file map
        const prefix = cfg.filePrefix || cfg.ccy;
        return `${prefix}_BILL_${tenor}.csv`;
    }

    const STALE_DAYS_FRESH = 5;
    const STALE_DAYS_STALE = 10;

    // ── G8 market-holiday calendar (mirror of index.html DQM) ──────────────
    // Business-day counting must skip weekends AND G8 settlement holidays,
    // otherwise a long weekend inflates the lag and flips healthy feeds to
    // stale. Union across jurisdictions = safe superset (only ever makes a
    // feed look fresher, never staler → no false alarms). Extend yearly.
    const G8_HOLIDAYS = {
        '2025-01-01':1,'2025-01-20':1,'2025-02-17':1,'2025-04-18':1,'2025-04-21':1,
        '2025-05-05':1,'2025-05-26':1,'2025-06-19':1,'2025-07-04':1,'2025-08-04':1,
        '2025-08-25':1,'2025-09-01':1,'2025-10-13':1,'2025-11-11':1,'2025-11-27':1,
        '2025-12-25':1,'2025-12-26':1,
        '2026-01-01':1,'2026-01-19':1,'2026-02-16':1,'2026-04-03':1,'2026-04-06':1,
        '2026-05-04':1,'2026-05-25':1,'2026-06-19':1,'2026-07-03':1,'2026-08-03':1,
        '2026-08-31':1,'2026-09-07':1,'2026-10-12':1,'2026-11-11':1,'2026-11-26':1,
        '2026-12-25':1,'2026-12-28':1,
        '2027-01-01':1,'2027-01-18':1,'2027-02-15':1,'2027-03-26':1,'2027-03-29':1,
        '2027-05-03':1,'2027-05-31':1,'2027-06-18':1,'2027-07-05':1,'2027-08-02':1,
        '2027-08-30':1,'2027-09-06':1,'2027-10-11':1,'2027-11-11':1,'2027-11-25':1,
        '2027-12-27':1,'2027-12-28':1,
        /* v2.7.0 (audit 2026-09-24): Japan was missing from the "G8 union" — the Sep-2026 Silver Week
           (21-22-23) flipped TONA/JGB to DEGRADED although the BoJ was closed. JP 2026-27 national holidays. */
        '2026-01-12':1,'2026-02-11':1,'2026-02-23':1,'2026-03-20':1,'2026-04-29':1,'2026-05-05':1,'2026-05-06':1,
        '2026-07-20':1,'2026-09-21':1,'2026-09-22':1,'2026-09-23':1,'2026-11-03':1,'2026-11-23':1,
        '2027-01-11':1,'2027-02-11':1,'2027-02-23':1,'2027-03-22':1,'2027-04-29':1,'2027-05-04':1,'2027-05-05':1,
        '2027-07-19':1,'2027-09-20':1,'2027-09-23':1,'2027-11-03':1,'2027-11-23':1
    };
    function isG8Holiday(dt) { return !!G8_HOLIDAYS[dt.toISOString().slice(0, 10)]; }

    // Per-feed business-day budgets. Daily market feeds settle T+1 and cross
    // weekends; policy rates are EVENT-DRIVEN (a flat inter-meeting series is
    // correct, not stale) so they get a wide inter-meeting budget.
    const FRESH_BD_DAILY = 5;     // LIVE while ≤ this many business days old
    const STALE_BD_DAILY = 12;    // beyond → fail
    const FRESH_BD_EVENT = 45;    // policy rates: ~inter-meeting gap
    const STALE_BD_EVENT = 110;
    const FRESH_BD_WEEKLY = 12;   // weekly feeds (legacy fallback; ACM is DAILY since acm_g8.py)
    const STALE_BD_WEEKLY = 30;
    const FRESH_BD_MONTHLY = 30;  // SNB bills etc.
    const STALE_BD_MONTHLY = 75;

    // v4: relaxed from 10 to 5 to allow NZD/CHF with higher lag
    const XCCY_MIN_OBS = 5;

    // v4: max forward-fill gap (days). Beyond this, leave NaN.
    // Policy rates: 30 days (rates change rarely)
    // Market rates: 7 days (must be recent to be valid)
    const FFILL_MAX_DAYS_POLICY = 30;
    const FFILL_MAX_DAYS_MARKET = 7;

    const csvCache = new Map();
    const loadStats = { ok: 0, fail: 0, byFile: {} };

    // ─────────────────────────────────────────────────────────────────────────
    // CSV LOADER
    // ─────────────────────────────────────────────────────────────────────────

    async function loadCSV(filename) {
        if (csvCache.has(filename)) return csvCache.get(filename);

        try {
            let text;
            if (global.G8NET && typeof global.G8NET.fetchText === 'function') {
                const res = await global.G8NET.fetchText(`data/${filename}`);
                text = res.text;
            } else {
                const url = `${REPO_RAW_BASE}/${filename}?t=${Date.now()}`;
                const response = await fetch(url);
                if (!response.ok) throw new Error(`HTTP ${response.status}`);
                text = await response.text();
            }

            const parsed = Papa.parse(text, {
                header: true,
                dynamicTyping: true,
                skipEmptyLines: true,
                transformHeader: (h) => h.trim().toLowerCase()
            });

            const rowCount = parsed.data.length;
            csvCache.set(filename, parsed.data);
            loadStats.ok++;
            loadStats.byFile[filename] = `OK (${rowCount} rows)`;
            return parsed.data;
        } catch (err) {
            console.error(`[CSV] ${filename}: ${err.message}`);
            csvCache.set(filename, null);
            loadStats.fail++;
            loadStats.byFile[filename] = `FAIL (${err.message})`;
            return null;
        }
    }

    // ─────────────────────────────────────────────────────────────────────────
    // DATE PARSER
    // ─────────────────────────────────────────────────────────────────────────

    function parseDate(s) {
        if (s instanceof Date) return s;
        if (s == null) return null;

        if (typeof s === 'number') {
            const str = String(s);
            if (str.length === 8) {
                const yr = parseInt(str.substring(0, 4), 10);
                const mo = parseInt(str.substring(4, 6), 10);
                const da = parseInt(str.substring(6, 8), 10);
                if (yr > 1900 && mo >= 1 && mo <= 12 && da >= 1 && da <= 31) {
                    return new Date(Date.UTC(yr, mo - 1, da));
                }
            }
            return new Date(s);
        }

        if (typeof s !== 'string') return null;
        const trimmed = s.trim();

        const compactMatch = trimmed.match(/^(\d{4})(\d{2})(\d{2})$/);
        if (compactMatch) return new Date(Date.UTC(+compactMatch[1], +compactMatch[2] - 1, +compactMatch[3]));

        const isoMatch = trimmed.match(/^(\d{4})-(\d{2})-(\d{2})/);
        if (isoMatch) return new Date(Date.UTC(+isoMatch[1], +isoMatch[2] - 1, +isoMatch[3]));

        const d = new Date(trimmed);
        return isNaN(d.getTime()) ? null : d;
    }

    // ─────────────────────────────────────────────────────────────────────────
    // NORMALIZE OHLCV
    // ─────────────────────────────────────────────────────────────────────────

    function normalizeOHLCV(rows) {
        if (!rows || rows.length === 0) return { dates: [], values: [] };
        const sample = rows[0];
        const dateCol = ['date', 'time', 'timestamp', 'datetime'].find((c) => c in sample);
        if (!dateCol) return { dates: [], values: [] };
        const valueCol = ['close', 'value', 'rate', 'yield', 'price', 'level'].find((c) => c in sample);
        if (!valueCol) return { dates: [], values: [] };

        const dates = [];
        const values = [];

        for (const row of rows) {
            const d = parseDate(row[dateCol]);
            const v = typeof row[valueCol] === 'number' ? row[valueCol] : parseFloat(row[valueCol]);
            if (d && !isNaN(v)) { dates.push(d); values.push(v); }
        }

        const idx = dates.map((_, i) => i).sort((a, b) => dates[a] - dates[b]);
        return { dates: idx.map((i) => dates[i]), values: idx.map((i) => values[i]) };
    }

    // v4: Forward-fill series to a target end date, filling business-day gaps
    // up to maxGapDays. Returns extended {dates, values} series.
    function forwardFillSeries(series, targetEndDate, maxGapDays) {
        if (!series || series.dates.length === 0) return series;
        if (!targetEndDate) return series;

        const sorted = series.dates.map((d, i) => ({ d, v: series.values[i] }))
            .sort((a, b) => a.d - b.d);

        const lastObs = sorted[sorted.length - 1];
        const lastDate = lastObs.d;
        const lastValue = lastObs.v;

        if (lastDate >= targetEndDate) return series;

        const gapDays = Math.floor((targetEndDate - lastDate) / 86400000);
        const fillDays = Math.min(gapDays, maxGapDays);

        if (fillDays <= 0) return series;

        const filledDates = [...sorted.map(o => o.d)];
        const filledValues = [...sorted.map(o => o.v)];

        let current = new Date(lastDate.getTime() + 86400000);
        let added = 0;
        while (added < fillDays && current <= targetEndDate) {
            const dow = current.getUTCDay();
            if (dow !== 0 && dow !== 6) {
                filledDates.push(new Date(current.getTime()));
                filledValues.push(lastValue);
                added++;
            }
            current = new Date(current.getTime() + 86400000);
        }

        return { dates: filledDates, values: filledValues };
    }

    // ─────────────────────────────────────────────────────────────────────────
    // BILLS CURVE
    // ─────────────────────────────────────────────────────────────────────────

    async function loadBillsCurve(ccyKey) {
        const cfg = BILLS_CATALOG[ccyKey];
        if (!cfg) return { dates: [], tenors: [], data: {}, available: [] };

        try {
            const sortedTenors = [...cfg.tenors].sort((a, b) => tenorToMonths(a) - tenorToMonths(b));

            const tenorRows = await Promise.all(
                sortedTenors.map(async (tenor) => {
                    try {
                        const rows = await loadCSV(billFile(ccyKey, tenor));
                        const series = rows ? normalizeOHLCV(rows) : null;
                        return { tenor, series };
                    } catch (err) {
                        console.error(`[Curve ${cfg.ccy}] tenor ${tenor} threw: ${err.message}`);
                        return { tenor, series: null };
                    }
                })
            );

            const tenorStatus = tenorRows.map((t) =>
                `${t.tenor}=${t.series && t.series.dates.length > 0 ? t.series.dates.length + 'obs' : 'EMPTY'}`
            ).join(', ');
            console.log(`[Curve ${cfg.ccy}] ${tenorStatus}`);

            const availableTenors = tenorRows.filter((t) => t.series && t.series.dates.length > 0);

            if (availableTenors.length === 0) {
                return { dates: [], tenors: [], data: {}, available: [] };
            }

            const allDatesSet = new Set();
            for (const t of availableTenors) {
                for (const d of t.series.dates) allDatesSet.add(d.getTime());
            }
            const allDates = [...allDatesSet].sort((a, b) => a - b).map((ts) => new Date(ts));

            const data = {};
            const tenors = [];

            for (const t of availableTenors) {
                tenors.push(t.tenor);
                const lookup = new Map();
                for (let i = 0; i < t.series.dates.length; i++) {
                    lookup.set(t.series.dates[i].getTime(), t.series.values[i]);
                }
                data[t.tenor] = allDates.map((d) => lookup.get(d.getTime()) ?? null);
            }

            return { dates: allDates, tenors, data, available: tenors };
        } catch (err) {
            console.error(`[Curve ${cfg.ccy}] FATAL:`, err);
            return { dates: [], tenors: [], data: {}, available: [] };
        }
    }

    function tenorToMonths(t) {
        const s = String(t).toLowerCase().trim();
        const m = s.match(/(\d+(?:\.\d+)?)\s*([myd]?)/);
        if (!m) return 9999;
        const n = parseFloat(m[1]);
        const unit = m[2];
        if (unit === 'y') return n * 12;
        if (unit === 'm' || unit === '') return n;
        if (unit === 'd') return n / 30;
        return n;
    }

    // ─────────────────────────────────────────────────────────────────────────
    // FRESHNESS
    // ─────────────────────────────────────────────────────────────────────────

    function daysSince(date) {
        if (!date) return Infinity;
        const ms = new Date() - date;
        return Math.floor(ms / 86400000);
    }

    // G8 business days between a date and today (skips weekends + G8 holidays)
    function businessDaysSince(date) {
        if (!date) return Infinity;
        const ld = new Date(date); ld.setHours(0, 0, 0, 0);
        if (isNaN(ld.getTime())) return Infinity;
        const today = new Date(); today.setHours(0, 0, 0, 0);
        let bd = 0, cur = new Date(ld), guard = 0;
        while (cur < today && guard++ < 600) {
            cur.setDate(cur.getDate() + 1);
            const day = cur.getDay();
            if (day !== 0 && day !== 6 && !isG8Holiday(cur)) bd++;
        }
        return bd;
    }

    // Budget by feed class. `cls` ∈ {'daily','event','weekly','monthly'}.
    // Defaults to 'daily' so existing callers keep working.
    function staleStatus(lastDate, cls) {
        // v5.2 (audit 2026-09 — one DQM engine): when the page-level G8DQM exists,
        // delegate to its computeStaleness with the same budgets it uses, so the
        // loader grid and §05 can never disagree. Future-dated effective rates
        // (IORB) are handled there (clamped to today).
        if (global.G8DQM && typeof global.G8DQM.computeStaleness === 'function') {
            const budget = cls === 'event' ? 45 : cls === 'weekly' ? 10 : cls === 'monthly' ? 30 : 5;
            const st = global.G8DQM.computeStaleness(String(lastDate).replace(/-/g, ''), budget);
            return st === 'LIVE' ? 'fresh' : st === 'DEAD' ? 'fail' : 'stale';
        }
        const bd = businessDaysSince(lastDate);
        let fresh, stale;
        switch (cls) {
            case 'event':   fresh = FRESH_BD_EVENT;   stale = STALE_BD_EVENT;   break;
            case 'weekly':  fresh = FRESH_BD_WEEKLY;  stale = STALE_BD_WEEKLY;  break;
            case 'monthly': fresh = FRESH_BD_MONTHLY; stale = STALE_BD_MONTHLY; break;
            default:        fresh = FRESH_BD_DAILY;   stale = STALE_BD_DAILY;
        }
        if (bd <= fresh) return 'fresh';
        if (bd <= stale) return 'stale';
        return 'fail';
    }

    // ─────────────────────────────────────────────────────────────────────────
    // ORCHESTRATION
    // ─────────────────────────────────────────────────────────────────────────

    async function loadAllRFR() {
        const out = {};
        const promises = Object.entries(RFR_FEEDS).map(async ([key, cfg]) => {
            const rows = await loadCSV(cfg.file);
            out[key] = { ...cfg, rows, series: rows ? normalizeOHLCV(rows) : null };
        });
        await Promise.all(promises);
        const okCount = Object.values(out).filter((f) => f.series && f.series.dates.length > 0).length;
        console.log(`[RFR Summary] ${okCount}/${Object.keys(RFR_FEEDS).length} feeds loaded`);
        return out;
    }

    async function loadAllBills() {
        const out = {};
        const promises = Object.entries(BILLS_CATALOG).map(async ([key, cfg]) => {
            const curve = await loadBillsCurve(key);
            out[key] = { ...cfg, rows: null, curve };
        });
        await Promise.all(promises);
        const okCount = Object.values(out).filter((f) => f.curve && f.curve.dates.length > 0).length;
        console.log(`[Bills Summary] ${okCount}/${Object.keys(BILLS_CATALOG).length} currencies with curve data`);
        return out;
    }

    // v5: NEW
    async function loadAllPolicy() {
        const out = {};
        const today = new Date().toISOString().slice(0, 10);
        const promises = Object.entries(POLICY_FEEDS).map(async ([key, cfg]) => {
            const rawRows = await loadCSV(cfg.file);
            const rows = rawRows && rawRows.filter(r => {
                const d = parseDate(r.date);
                return d && !isNaN(d.getTime()) && d.toISOString().slice(0, 10) <= today;
            });
            out[key] = { ...cfg, rows, series: rows ? normalizeOHLCV(rows) : null };
        });
        await Promise.all(promises);
        const okCount = Object.values(out).filter((f) => f.series && f.series.dates.length > 0).length;
        console.log(`[Policy Summary] ${okCount}/${Object.keys(POLICY_FEEDS).length} policy feeds loaded`);
        return out;
    }

    // v6: parser for own ACM G8 CSVs. NOTE: loadCSV lowercases all headers via
    // transformHeader, so columns arrive as date/y10_fit/rny10/tp10 (not DATE/...).
    // series.values = tp10 (keeps quality-grid / header compat); .fit/.rn carried
    // alongside so the chart can show the Yield = RN + TP decomposition.
    function parseACMG8(rows) {
        if (!rows || rows.length === 0) return { dates: [], values: [], fit: [], rn: [] };
        const recs = [];
        for (const row of rows) {
            const d = parseDate(row.date);
            const tp = typeof row.tp10 === 'number' ? row.tp10 : parseFloat(row.tp10);
            if (!d || isNaN(tp)) continue;
            const ft = typeof row.y10_fit === 'number' ? row.y10_fit : parseFloat(row.y10_fit);
            const rn = typeof row.rny10 === 'number' ? row.rny10 : parseFloat(row.rny10);
            recs.push({ d, tp, ft, rn });
        }
        recs.sort((a, b) => a.d - b.d);
        return {
            dates:  recs.map((r) => r.d),
            values: recs.map((r) => r.tp),
            fit:    recs.map((r) => r.ft),
            rn:     recs.map((r) => r.rn)
        };
    }

    // v6: loads the 8 G8 ACM term-premium feeds (own engine; K read from the QUALITY column)
    async function loadACM() {
        const out = {};
        const promises = Object.entries(ACM_FEED).map(async ([key, cfg]) => {
            const rows = await loadCSV(cfg.file);
            out[key] = { ...cfg, rows, series: rows ? parseACMG8(rows) : null };
            // v5.7 (audit 2026-09-24): the model order comes from the file, not from a hardcoded
            // "K=5" label — every ACM_G8_*.csv carries QUALITY=ACM_K3_<n>m today (CAD included).
            if (rows && rows.length) {
                // v2.9.5: number of rows at the end of the file that are estimates (QUALITY NOWCAST)
                let tail = 0;
                while (tail < rows.length && /NOWCAST/i.test(String(rows[rows.length - 1 - tail].quality || ''))) tail++;
                out[key].estTail = tail;
                const q0 = String(rows[rows.length - 1].quality || '');
                const mk = q0.match(/ACM_K(\d)(?:_(\d+)m)?/i);
                if (mk) {
                    out[key].kLabel = 'ACM K=' + mk[1] + (mk[2] ? ' · ' + mk[2] + 'm sample' : '') +
                        (/NOWCAST/i.test(q0) ? ' · EST tail' : '') + (/SHORT/i.test(q0) ? ' · short sample' : '') +
                        (/FFILL/i.test(q0) ? ' · last row uses a curve carried forward (ffill)' : '');   // acta P-3
                    if (key !== 'nzd' && key !== 'chf') out[key].source = 'G8 ACM K=' + mk[1];
                }
            }
            // v5.4: NZD file may be the SYNTH proxy (QUALITY column) or a real ACM fit — label accordingly
            if (key === 'nzd' && rows && rows.length) {
                const q = String(rows[rows.length - 1].quality || '');
                const synth = /synth/i.test(q);
                out[key].source = synth ? 'SYNTH (AUD anchor, proxy)' : 'G8 ACM K=3 (RBNZ B2 1985+)';
                out[key].label  = synth ? 'NZD 10Y TP (SYNTH)' : 'NZD ACM 10Y TP';
            }
            // v5.5: CHF — real fit on the SNB zero curve. P-9 (acta P-9): the frozen 2025-07 file (no QUALITY
            // column) is no longer plotted — owner rule: nothing older than monthly → NO DISPONIBLE.
            if (key === 'chf' && rows && rows.length) {
                const q = String(rows[rows.length - 1].quality || '');
                if (!q) { out[key].series = null; out[key].source = 'UNAVAILABLE (no current SNB fit)'; out[key].label = 'CHF ACM 10Y TP — UNAVAILABLE'; }
                else { out[key].source = 'G8 ACM K=3 (SNB rendeiduebd 1988+)' + (/nowcast/i.test(q) ? ' · EST tail' : ''); out[key].label = 'CHF ACM 10Y TP'; }
            }
            // P-9: ninguna serie ACM cuyo último dato tenga más de un mes se pinta como vigente
            const ser = out[key].series;
            if (ser && ser.dates && ser.dates.length) {
                const last = new Date(ser.dates[ser.dates.length - 1]);
                if (!isNaN(last) && (Date.now() - last.getTime()) / 864e5 > 35) {
                    out[key].series = null;
                    out[key].source = 'UNAVAILABLE (last value ' + last.toISOString().slice(0, 10) + ', more than one month old)';
                    out[key].label = (cfg.label || key) + ' — UNAVAILABLE';
                }
            }
        });
        await Promise.all(promises);
        const okCount = Object.values(out).filter((f) => f.series && f.series.dates.length > 0).length;
        console.log(`[ACM G8 Summary] ${okCount}/${Object.keys(ACM_FEED).length} ACM feeds loaded`);
        return out;
    }

    // ─────────────────────────────────────────────────────────────────────────
    // PUBLIC API
    // ─────────────────────────────────────────────────────────────────────────

    global.G8DataLoader = {
        FEEDS: { rfr: RFR_FEEDS, bills: BILLS_CATALOG, policy: POLICY_FEEDS, acm: ACM_FEED },
        loadCSV, loadAllRFR, loadAllBills, loadAllPolicy, loadACM,
        normalizeSeries: normalizeOHLCV,
        forwardFillSeries,
        daysSince, businessDaysSince, staleStatus, parseDate, tenorToMonths,
        loadStats, REPO_RAW_BASE, XCCY_MIN_OBS,
        FFILL_MAX_DAYS_POLICY, FFILL_MAX_DAYS_MARKET,
        VERSION: 'v5.6'
    };

})(window);
