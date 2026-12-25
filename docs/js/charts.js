/* =============================================================================
   G8 MACRO PIPELINE — Charts v5 (POLICY + ACM)
   v5 changes:
   - renderPolicyChart (Section 05): 4 policy rate lines, 90D lookback
   - renderACMChart (Section 06): 1Y line of USD 10Y term premium + Z-score footer
   - Quality Monitor extended: now includes the 5 new feeds (4 policy + 1 ACM)
   - init() loads all 4 catalogs in parallel
   v4 baseline preserved:
   - XCCY forward-fill, CHF SARON proxy, 5-currency basis bar
   ============================================================================= */

(function (global) {
    'use strict';

    const COLORS = {
        bg: '#090d13', bgPanel: '#0f131a', grid: '#1c2330', gridDim: '#151b25',
        text: '#dce0e8', textDim: '#9ba3b4', textMuted: '#6b7388',
        gold: '#fdb813', green: '#00c853', red: '#ff4b4b', amber: '#ffaa00',
        teal: '#00b4a0', blue: '#4a9eff', purple: '#c77dff',
        pink: '#ff6ec7', cyan: '#22d3ee',
        chfProxy: '#888888'
    };

    const CCY_COLOR = {
        USD: COLORS.blue, EUR: COLORS.gold, GBP: COLORS.red, JPY: COLORS.green,
        /* v5.7 (audit 2026-09-24): AUD was amber #ffaa00 ≈ EUR gold #fdb813 and NZD teal ≈ JPY green —
           indistinguishable in the 8-line §03 chart. Eight distinct hues now. */
        AUD: COLORS.pink, NZD: COLORS.cyan, CAD: COLORS.purple, CHF: COLORS.text
    };

    const PLOTLY_BASE_LAYOUT = {
        paper_bgcolor: COLORS.bg, plot_bgcolor: COLORS.bg,
        font: { family: "'JetBrains Mono', monospace", size: 11, color: COLORS.text },
        margin: { l: 60, r: 30, t: 30, b: 50 },
        xaxis: { gridcolor: COLORS.grid, zerolinecolor: COLORS.grid, linecolor: COLORS.grid, tickfont: { color: COLORS.textDim, size: 10 }, showspikes: false },
        yaxis: { gridcolor: COLORS.grid, zerolinecolor: COLORS.grid, linecolor: COLORS.grid, tickfont: { color: COLORS.textDim, size: 10 }, showspikes: false },
        legend: { font: { color: COLORS.textDim, size: 10 }, bgcolor: 'rgba(15, 19, 26, 0.8)', bordercolor: COLORS.grid, borderwidth: 1, orientation: 'h', x: 0, y: -0.15 },
        hoverlabel: { bgcolor: COLORS.bgPanel, bordercolor: COLORS.gold, font: { family: "'JetBrains Mono', monospace", size: 11, color: COLORS.text } }
    };

    const PLOTLY_CONFIG = {
        responsive: true, displaylogo: false,
        modeBarButtonsToRemove: ['lasso2d', 'select2d', 'autoScale2d', 'toggleSpikelines'],
        displayModeBar: 'hover'
    };

    function setLoading(id) { const el = document.getElementById(id); if (el) el.innerHTML = '<div class="chart-loading">Loading data</div>'; }
    /* v5.7: Plotly.newPlot appends to the container — the "Loading data" div (and its
       spinner ::before) stayed in the DOM under the plot (stray orange dot in §03). */
    function plotInto(id, traces, layout, cfg) {
        const el = document.getElementById(id);
        if (el && el.querySelector('.chart-loading, .chart-error')) el.innerHTML = '';
        return Plotly.newPlot(id, traces, layout, cfg);
    }
    function setError(id, msg) { const el = document.getElementById(id); if (el) el.innerHTML = `<div class="chart-error">⚠ ${msg}</div>`; }

    function formatDate(d) {
        if (!d) return '—';
        return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, '0')}-${String(d.getUTCDate()).padStart(2, '0')}`;
    }

    function filterLastNDays(series, days) {
        if (!series || series.dates.length === 0) return series;
        const lastDate = series.dates[series.dates.length - 1];
        const cutoff = new Date(lastDate.getTime() - days * 86400000);
        const dates = [], values = [];
        for (let i = 0; i < series.dates.length; i++) {
            if (series.dates[i] >= cutoff) { dates.push(series.dates[i]); values.push(series.values[i]); }
        }
        return { dates, values };
    }

    function tenorToMonths(t) {
        const s = String(t).toLowerCase().trim();
        const m = s.match(/(\d+(?:\.\d+)?)\s*([myd]?)/);
        if (!m) return 9999;
        const n = parseFloat(m[1]);
        if (m[2] === 'y') return n * 12;
        if (m[2] === 'd') return n / 30;
        return n;
    }

    // ─────────────────────────────────────────────────────────────────────────
    // RFR CHART (Section 01)
    // ─────────────────────────────────────────────────────────────────────────

    function renderRFRChart(rfrData) {
        const traces = [];
        const order = ['estr', 'sonia', 'saron', 'aonia', 'tona', 'corra', 'ocr', 'sofr'];
        for (const key of order) {
            const feed = rfrData[key];
            if (!feed || !feed.series || feed.series.dates.length === 0) continue;
            const f = filterLastNDays(feed.series, 90);
            traces.push({
                x: f.dates, y: f.values, type: 'scatter', mode: 'lines',
                name: `${feed.label} (${feed.ccy})`,
                line: { color: CCY_COLOR[feed.ccy] || COLORS.text, width: 1.8 },
                hovertemplate: `<b>${feed.label}</b><br>%{x|%Y-%m-%d}<br>%{y:.3f}%<extra></extra>`
            });
        }
        if (traces.length === 0) { setError('chart-rfr', 'No RFR data available'); return; }
        const layout = {
            ...PLOTLY_BASE_LAYOUT,
            yaxis: { ...PLOTLY_BASE_LAYOUT.yaxis, title: { text: 'Rate (%)', font: { color: COLORS.textDim, size: 11 } }, tickformat: '.2f' },
            xaxis: { ...PLOTLY_BASE_LAYOUT.xaxis, type: 'date', tickformat: '%b %d' },
            showlegend: true
        };
        plotInto('chart-rfr', traces, layout, PLOTLY_CONFIG);
    }

    // ─────────────────────────────────────────────────────────────────────────
    // CURVES GRID (Section 02)
    // ─────────────────────────────────────────────────────────────────────────

    function renderCurvesGrid(billsData) {
        const grid = document.getElementById('curves-grid');
        if (!grid) return;
        const order = ['us', 'eur', 'gbp', 'jpy', 'aud', 'nzd', 'cad', 'chf'];
        grid.innerHTML = '';
        for (const key of order) {
            const feed = billsData[key];
            const ccyLower = feed?.ccy?.toLowerCase() || key;
            const cell = document.createElement('div');
            cell.className = 'curve-cell';
            cell.innerHTML = `
                <div class="curve-header">
                    <span class="curve-ccy ${ccyLower}">${feed?.ccy || key.toUpperCase()}</span>
                    <span class="curve-slope" id="slope-${key}">—</span>
                </div>
                <div class="curve-chart" id="curve-${key}"></div>
            `;
            grid.appendChild(cell);
            renderSingleCurve(`curve-${key}`, feed, key);
        }
    }

    function renderSingleCurve(containerId, feed, key) {
        if (!feed || !feed.curve || feed.curve.dates.length === 0) {
            setError(containerId, 'No curve data');
            return;
        }
        const curve = feed.curve;
        const dates = curve.dates;
        const lastIdx = dates.length - 1;
        const targetDate = new Date(dates[lastIdx].getTime() - 30 * 86400000);
        let prevIdx = lastIdx;
        for (let i = lastIdx; i >= 0; i--) { if (dates[i] <= targetDate) { prevIdx = i; break; } }
        const sortedTenors = [...curve.tenors].sort((a, b) => tenorToMonths(a) - tenorToMonths(b));
        const xLabels = sortedTenors.map((t) => t.toUpperCase());
        const yLatest = sortedTenors.map((t) => curve.data[t]?.[lastIdx] ?? null);
        const yPrev = sortedTenors.map((t) => curve.data[t]?.[prevIdx] ?? null);
        const ccyColor = CCY_COLOR[feed.ccy] || COLORS.text;
        const traces = [
            { x: xLabels, y: yPrev, type: 'scatter', mode: 'lines+markers', name: '30D ago',
              line: { color: COLORS.textMuted, width: 1, dash: 'dot' },
              marker: { size: 4, color: COLORS.textMuted },
              hovertemplate: `30D ago<br>%{x}: %{y:.2f}%<extra></extra>` },
            { x: xLabels, y: yLatest, type: 'scatter', mode: 'lines+markers', name: 'Latest',
              line: { color: ccyColor, width: 2 },
              marker: { size: 6, color: ccyColor },
              hovertemplate: `Latest<br>%{x}: %{y:.2f}%<extra></extra>` }
        ];
        const layout = {
            ...PLOTLY_BASE_LAYOUT,
            margin: { l: 40, r: 15, t: 10, b: 35 },
            xaxis: { ...PLOTLY_BASE_LAYOUT.xaxis, tickfont: { color: COLORS.textDim, size: 9 } },
            yaxis: { ...PLOTLY_BASE_LAYOUT.yaxis, tickfont: { color: COLORS.textDim, size: 9 }, tickformat: '.2f' },
            showlegend: false, height: 180
        };
        Plotly.newPlot(containerId, traces, layout, { ...PLOTLY_CONFIG, displayModeBar: false });
        const validLatest = yLatest.filter((v) => v != null);
        if (validLatest.length >= 2) {
            const slope = (validLatest[validLatest.length - 1] - validLatest[0]) * 100;
            const slopeEl = document.getElementById(`slope-${key}`);
            if (slopeEl) {
                slopeEl.textContent = `slope ${slope >= 0 ? '+' : ''}${slope.toFixed(0)}bps`;
                slopeEl.style.color = slope >= 0 ? COLORS.green : COLORS.red;
            }
        }
    }

    // ─────────────────────────────────────────────────────────────────────────
    // XCCY CHART (Section 03) — v4 with forward-fill + CHF proxy
    // ─────────────────────────────────────────────────────────────────────────

    function renderXCCYChart(rfrData, billsData) {
        const usdRFR = rfrData.sofr;
        const usdBills = billsData.us;

        if (!usdRFR || !usdRFR.series || usdRFR.series.dates.length === 0) {
            setError('chart-xccy', 'USD anchor (SOFR) unavailable'); return;
        }
        if (!usdBills || !usdBills.curve || usdBills.curve.dates.length === 0) {
            setError('chart-xccy', 'USD anchor (Treasuries) unavailable'); return;
        }

        const pairs = [
            { rfrKey: 'estr',  billsKey: 'eur', label: 'EUR',   isProxy: false },
            { rfrKey: 'sonia', billsKey: 'gbp', label: 'GBP',   isProxy: false },
            { rfrKey: 'aonia', billsKey: 'aud', label: 'AUD',   isProxy: false },
            { rfrKey: 'tona',  billsKey: 'jpy', label: 'JPY',   isProxy: false },
            { rfrKey: 'corra', billsKey: 'cad', label: 'CAD',   isProxy: false }
        ];

        const results = pairs.map((p) => {
            const ccyRFR = rfrData[p.rfrKey];
            const ccyBills = billsData[p.billsKey];
            return { 
                label: p.label, 
                isProxy: p.isProxy,
                ...computeXCCYBasis(usdRFR, usdBills, ccyRFR, ccyBills, p.label) 
            };
        }).filter((r) => r.zScore !== null);

        if (results.length === 0) {
            setError('chart-xccy', 'Insufficient overlapping data for XCCY basis'); return;
        }
        console.log(`[XCCY] Computed basis for ${results.length} currencies`);
        results.sort((a, b) => Math.abs(b.zScore) - Math.abs(a.zScore));

        const labels = results.map((r) => r.label);
        const zValues = results.map((r) => r.zScore);
        
        const colors = results.map((r) => {
            if (r.isProxy) return COLORS.chfProxy;
            const z = r.zScore;
            return Math.abs(z) > 2.0 ? COLORS.red : Math.abs(z) > 1.0 ? COLORS.amber : COLORS.green;
        });

        const traces = [{
            x: labels, y: zValues, type: 'bar',
            marker: { color: colors, line: { color: COLORS.grid, width: 1 } },
            text: results.map((r) => `${r.basisBps >= 0 ? '+' : ''}${r.basisBps.toFixed(0)}bps`),
            textposition: 'outside',
            textfont: { color: COLORS.textDim, size: 10 },
            hovertemplate: results.map((r) => 
                r.isProxy 
                ? `<b>%{x}</b> (proxy: SNB Policy)<br>Z-score: %{y:.2f}σ<br>Basis: %{text}<br><i>Not real SARON</i><extra></extra>`
                : `<b>%{x}</b><br>Z-score: %{y:.2f}σ<br>Basis: %{text}<extra></extra>`
            )
        }];
        const layout = {
            ...PLOTLY_BASE_LAYOUT,
            yaxis: { 
                ...PLOTLY_BASE_LAYOUT.yaxis, 
                title: { text: 'Z-score (252D)', font: { color: COLORS.textDim, size: 11 } }, 
                tickformat: '.1f', 
                zeroline: true, 
                zerolinecolor: COLORS.textMuted, 
                zerolinewidth: 1 
            },
            shapes: [
                { type: 'line', xref: 'paper', x0: 0, x1: 1, y0: 2, y1: 2, line: { color: COLORS.red, width: 1, dash: 'dash' } },
                { type: 'line', xref: 'paper', x0: 0, x1: 1, y0: -2, y1: -2, line: { color: COLORS.red, width: 1, dash: 'dash' } }
            ],
            showlegend: false
        };
        Plotly.newPlot('chart-xccy', traces, layout, PLOTLY_CONFIG);
    }

    function computeXCCYBasis(usdRFR, usdBills, ccyRFR, ccyBills, label) {
        if (!ccyRFR || !ccyRFR.series || !ccyBills || !ccyBills.curve || ccyBills.curve.dates.length === 0) {
            console.warn(`[XCCY ${label}] missing inputs`);
            return { zScore: null, basisBps: null };
        }
        const usdTenor = pickShortTenor(usdBills.curve.tenors);
        const ccyTenor = pickShortTenor(ccyBills.curve.tenors);
        if (!usdTenor || !ccyTenor) { 
            console.warn(`[XCCY ${label}] no short tenor`); 
            return { zScore: null, basisBps: null }; 
        }

        const dates_pool = [
            usdRFR.series.dates[usdRFR.series.dates.length - 1],
            ccyRFR.series.dates[ccyRFR.series.dates.length - 1],
            usdBills.curve.dates[usdBills.curve.dates.length - 1],
            ccyBills.curve.dates[ccyBills.curve.dates.length - 1],
        ].filter(Boolean);
        const targetEnd = new Date(Math.max(...dates_pool.map(d => d.getTime())));

        const FFILL_POLICY = global.G8DataLoader?.FFILL_MAX_DAYS_POLICY ?? 30;
        const FFILL_MARKET = global.G8DataLoader?.FFILL_MAX_DAYS_MARKET ?? 7;
        const ffillFn = global.G8DataLoader?.forwardFillSeries;

        const ccyFfillDays = (label === 'CHF*' || label === 'NZD') ? FFILL_POLICY : FFILL_MARKET;
        const usdRFRFilled = ffillFn ? ffillFn(usdRFR.series, targetEnd, FFILL_MARKET) : usdRFR.series;
        const ccyRFRFilled = ffillFn ? ffillFn(ccyRFR.series, targetEnd, ccyFfillDays) : ccyRFR.series;

        const usdRFRMap = seriesToMap(usdRFRFilled);
        const ccyRFRMap = seriesToMap(ccyRFRFilled);
        const usdBillsMap = curveToMap(usdBills.curve, usdTenor);
        const ccyBillsMap = curveToMap(ccyBills.curve, ccyTenor);

        const commonDates = [...usdRFRMap.keys()]
            .filter((d) => ccyRFRMap.has(d) && usdBillsMap.has(d) && ccyBillsMap.has(d))
            .sort();

        const minObs = global.G8DataLoader?.XCCY_MIN_OBS ?? 5;
        if (commonDates.length < minObs) {
            console.warn(`[XCCY ${label}] only ${commonDates.length} common dates (need ${minObs})`);
            return { zScore: null, basisBps: null };
        }

        console.log(`[XCCY ${label}] computing with ${commonDates.length} common dates`);

        const basis = commonDates.map((d) => {
            const usdLeg = (usdRFRMap.get(d) - usdBillsMap.get(d)) * 100;
            const ccyLeg = (ccyRFRMap.get(d) - ccyBillsMap.get(d)) * 100;
            return ccyLeg - usdLeg;
        });

        const window = Math.min(252, basis.length);
        const windowData = basis.slice(-window);
        const mean = windowData.reduce((a, b) => a + b, 0) / windowData.length;
        const variance = windowData.reduce((a, b) => a + (b - mean) ** 2, 0) / windowData.length;
        const stdev = Math.sqrt(variance);
        const latest = basis[basis.length - 1];
        const zScore = stdev > 0 ? (latest - mean) / stdev : 0;

        return { zScore, basisBps: latest, obs: basis.length };
    }

    function pickShortTenor(tenors) {
        const sorted = [...tenors].sort((a, b) => tenorToMonths(a) - tenorToMonths(b));
        for (const target of ['3m', '6m', '1y']) {
            const match = sorted.find((t) => String(t).toLowerCase().replace(/\s/g, '') === target);
            if (match) return match;
        }
        return sorted[0];
    }

    function seriesToMap(series) {
        const m = new Map();
        for (let i = 0; i < series.dates.length; i++) m.set(formatDate(series.dates[i]), series.values[i]);
        return m;
    }

    function curveToMap(curve, tenor) {
        const m = new Map();
        const values = curve.data[tenor];
        if (!values) return m;
        for (let i = 0; i < curve.dates.length; i++) {
            if (values[i] != null) m.set(formatDate(curve.dates[i]), values[i]);
        }
        return m;
    }

    // ─────────────────────────────────────────────────────────────────────────
    // POLICY CHART (Section 05) — v5 NEW
    // ─────────────────────────────────────────────────────────────────────────

    function renderPolicyChart(policyData) {
        const traces = [];
        const order = ['us_policy', 'eu_policy', 'gb_policy', 'jp_policy', 'ch_policy', 'au_policy', 'ca_policy', 'nz_policy'];   // v5.2: G8-complete
        for (const key of order) {
            const feed = policyData[key];
            if (!feed || !feed.series || feed.series.dates.length === 0) continue;
            const f = filterLastNDays(feed.series, 90);
            /* v5.7: event-driven series (BIS WS_CBPOL) only print on changes/fixing days, so each
               line used to stop at its own last observation (RBA "ended" 10-sep). Hold the last
               value to today as a step — the rate is still in force. Hover says so. */
            const xs = f.dates.slice(), ys = f.values.slice();
            const today = new Date(); today.setUTCHours(0, 0, 0, 0);
            if (xs.length && xs[xs.length - 1] < today) { xs.push(today); ys.push(ys[ys.length - 1]); }
            traces.push({
                x: xs, y: ys, type: 'scatter', mode: 'lines',
                name: `${feed.label} (${feed.ccy})`,
                line: { color: CCY_COLOR[feed.ccy] || COLORS.text, width: 1.8, shape: 'hv' },
                hovertemplate: `<b>${feed.label}</b><br>%{x|%Y-%m-%d}<br>%{y:.2f}% (vigente)<extra></extra>`
            });
        }
        if (traces.length === 0) { setError('chart-policy', 'No Policy Rate data available'); return; }
        const layout = {
            ...PLOTLY_BASE_LAYOUT,
            yaxis: { ...PLOTLY_BASE_LAYOUT.yaxis, title: { text: 'Policy Rate (%)', font: { color: COLORS.textDim, size: 11 } }, tickformat: '.2f' },
            xaxis: { ...PLOTLY_BASE_LAYOUT.xaxis, type: 'date', tickformat: '%b %d' },
            hovermode: 'x unified', showlegend: true
        };
        plotInto('chart-policy', traces, layout, PLOTLY_CONFIG);
    }

    // ─────────────────────────────────────────────────────────────────────────
    // ACM TERM PREMIUM CHART (Section 06) — v5 NEW
    // ─────────────────────────────────────────────────────────────────────────

    // ─────────────────────────────────────────────────────────────────────────
    // ACM TERM PREMIUM CHART (Section 04) — v6: multi-currency G8 + selector
    // ─────────────────────────────────────────────────────────────────────────

    let _acmData = null;
    let _acmCcy  = 'usd';
    const _ACM_ORDER = ['usd', 'eur', 'gbp', 'chf', 'aud', 'cad', 'jpy', 'nzd'];   // v5.3: + NZD (SYNTH)

    function hexToRgba(hex, a) {
        const h = String(hex).replace('#', '');
        const n = h.length === 3 ? h.split('').map((c) => c + c).join('') : h;
        const r = parseInt(n.substring(0, 2), 16);
        const g = parseInt(n.substring(2, 4), 16);
        const b = parseInt(n.substring(4, 6), 16);
        return `rgba(${r}, ${g}, ${b}, ${a})`;
    }

    function renderACMChart(acmData) {
        _acmData = acmData;
        // default to USD if present, else first currency with data
        if (!_acmData[_acmCcy] || !_acmData[_acmCcy].series || !_acmData[_acmCcy].series.dates.length) {
            const firstOk = _ACM_ORDER.find((k) => _acmData[k] && _acmData[k].series && _acmData[k].series.dates.length);
            if (firstOk) _acmCcy = firstOk;
        }
        // wire the currency selector once
        const sel = document.getElementById('acm-ccy-selector');
        if (sel && !sel._wired) {
            sel.addEventListener('click', (e) => {
                const btn = e.target.closest('[data-acm-ccy]');
                if (!btn) return;
                const k = btn.getAttribute('data-acm-ccy');
                if (!_acmData[k] || !_acmData[k].series || !_acmData[k].series.dates.length) return;
                _acmCcy = k;
                _syncACMSelector();
                _drawACM(k);
            });
            sel._wired = true;
        }
        _syncACMSelector();
        _drawACM(_acmCcy);
    }

    function _syncACMSelector() {
        const sel = document.getElementById('acm-ccy-selector');
        if (!sel) return;
        sel.querySelectorAll('[data-acm-ccy]').forEach((b) => {
            const k = b.getAttribute('data-acm-ccy');
            const has = _acmData && _acmData[k] && _acmData[k].series && _acmData[k].series.dates.length;
            b.classList.toggle('active', k === _acmCcy);
            if (k === 'chf' && has) {   // v5.5: FROZEN tag until the SNB-curve fit lands
                const frozen = /frozen/i.test(String(_acmData[k].source || ''));
                b.textContent = frozen ? 'CHF·FROZEN' : 'CHF';
                b.title = frozen ? 'Own ACM K=5 on the SNB cube, frozen in 2025-07.' : 'Own ACM K=3 on the SNB zero-coupon curve (rendeiduebd, 1988+), fetched locally on the Mac.';
            }
            if (k === 'nzd' && has) {   // v5.4: label follows the file (real ACM fit vs SYNTH proxy)
                const synth = /synth/i.test(String(_acmData[k].source || ''));
                b.textContent = synth ? 'NZD·SYNTH' : 'NZD';
                b.title = synth ? 'Synthetic proxy: TP_AUD + 0.4·(NOM_NZD − NOM_AUD). Not an ACM fit.'
                                : 'Own ACM K=3 on the RBNZ B2 curve (90d, 1/2/5/10Y) 1985+ — same formula as the rest.';
            }
            b.style.opacity = has ? '' : '0.35';
            b.style.pointerEvents = has ? '' : 'none';
        });
    }

    function _drawACM(key) {
        const feed = _acmData && _acmData[key];
        if (!feed || !feed.series || feed.series.dates.length === 0) {
            setError('chart-acm', `No ACM data for ${(key || '').toUpperCase()}`);
            return;
        }
        const s = feed.series;
        const color = CCY_COLOR[feed.ccy] || COLORS.gold;

        // v2.9.5: the estimated tail is drawn apart (dotted, amber) and named EST
        const firstEst = feed.estTail ? s.dates.length - feed.estTail : -1;
        const cutAt = firstEst > 0 ? firstEst : s.dates.length;
        const traces = [{
            x: s.dates.slice(0, cutAt), y: s.values.slice(0, cutAt), type: 'scatter', mode: 'lines',
            name: `${feed.ccy} TP 10Y`,
            line: { color: color, width: 1.8 },
            fill: 'tozeroy', fillcolor: hexToRgba(color, 0.08),
            hovertemplate: `<b>${feed.ccy} TP 10Y</b><br>%{x|%Y-%m-%d}<br>%{y:+.2f}%<extra></extra>`
        }];
        if (firstEst > 0) traces.push({
            x: s.dates.slice(firstEst - 1), y: s.values.slice(firstEst - 1), type: 'scatter', mode: 'lines',
            name: `${feed.ccy} TP 10Y EST`, line: { color: '#ff8c42', width: 1.8, dash: 'dot' },
            hovertemplate: `<b>${feed.ccy} TP 10Y EST</b><br>%{x|%Y-%m-%d}<br>%{y:+.2f}% EST<extra></extra>`
        });

        const layout = {
            ...PLOTLY_BASE_LAYOUT,
            yaxis: {
                ...PLOTLY_BASE_LAYOUT.yaxis,
                title: { text: 'Term Premium (%)', font: { color: COLORS.textDim, size: 11 } },
                tickformat: '+.2f', zeroline: true,
                zerolinecolor: COLORS.textMuted, zerolinewidth: 1
            },
            /* v5.7: '%Y' on semi-annual auto ticks printed every year twice (2022 2022 2023 …) */
            xaxis: { ...PLOTLY_BASE_LAYOUT.xaxis, type: 'date', tickformat: '%Y', dtick: 'M12' },
            showlegend: false,
            annotations: firstEst > 0 ? [{ xref: 'paper', yref: 'paper', x: 0.99, y: 0.98, xanchor: 'right', showarrow: false,
                font: { color: '#ff8c42', size: 12 },
                text: `EST since ${formatDate(s.dates[firstEst])}: last value ${s.values[s.values.length - 1].toFixed(2)}% EST (dotted)` }] : []
        };
        plotInto('chart-acm', traces, layout, PLOTLY_CONFIG);

        // footer: latest TP + ACM decomposition + Z-score.
        // v5.7: the ACM CSVs are DAILY since acm_g8.py — the old 60-obs window was ~3 months
        // labelled "Z 5Y". Now 252 business days, same window as §01 (Z 252D).
        const footerEl = document.getElementById('acm-footer-note');
        if (footerEl) {
            const v = s.values, n = v.length;
            const latest = v[n - 1];
            const win = Math.min(252, n);
            const wd = v.slice(-win);
            const mean = wd.reduce((a, b) => a + b, 0) / wd.length;
            const sd = Math.sqrt(wd.reduce((a, b) => a + (b - mean) ** 2, 0) / wd.length);
            const z = sd > 0 ? (latest - mean) / sd : 0;
            const fit = s.fit ? s.fit[n - 1] : NaN, rn = s.rn ? s.rn[n - 1] : NaN;
            const lastDate = formatDate(s.dates[n - 1]);
            footerEl.innerHTML =
                `<b style="color:${color}">${feed.ccy}</b> · ` +
                `TP <b style="color:${color}">${latest >= 0 ? '+' : ''}${latest.toFixed(2)}%${firstEst > 0 ? ' EST' : ''}</b> · ` +
                ((isFinite(fit) && isFinite(rn))
                    ? `Yield ${fit.toFixed(2)}% = RN ${rn.toFixed(2)}% + TP ${latest.toFixed(2)}% · ` : '') +
                `Z 252D <b>${z >= 0 ? '+' : ''}${z.toFixed(2)}σ</b> · ` +
                (feed.kLabel ? `${feed.kLabel} · ` : '') +
                `${n} obs · Last ${lastDate}`;
        }
    }

    // ─────────────────────────────────────────────────────────────────────────
    // QUALITY MONITOR (Section 04) — v5 extended with Policy + ACM
    // ─────────────────────────────────────────────────────────────────────────

    function renderQualityGrid(rfrData, billsData, policyData, acmData) {
        const grid = document.getElementById('quality-grid');
        if (!grid) return;
        grid.innerHTML = '';
        const allFeeds = [];
        Object.entries(rfrData).forEach(([k, f]) => {
            if (k === 'chpol') return;
            allFeeds.push({ key: `rfr-${k}`, label: f.label, ccy: f.ccy, source: f.source, type: 'RFR', series: f.series, eventDriven: !!f.eventDriven });
        });
        Object.entries(billsData).forEach(([k, f]) => allFeeds.push({ key: `bills-${k}`, label: f.label, ccy: f.ccy, source: f.source, type: 'Bills', series: f.curve ? { dates: f.curve.dates } : null, cls: f.cls }));

        // v5: add Policy feeds
        if (policyData) {
            Object.entries(policyData).forEach(([k, f]) => allFeeds.push({ key: `policy-${k}`, label: f.label, ccy: f.ccy, source: f.source, type: 'Policy', series: f.series }));
        }

        // v5: add ACM feed
        if (acmData) {
            Object.entries(acmData).forEach(([k, f]) => allFeeds.push({ key: `acm-${k}`, label: f.label, ccy: f.ccy, source: f.source, type: 'TermPrem', series: f.series }));
        }

        for (const f of allFeeds) {
            const cell = document.createElement('div');
            cell.className = 'quality-cell';
            const hasData = f.series && f.series.dates.length > 0;
            const lastDate = hasData ? f.series.dates[f.series.dates.length - 1] : null;
            const cls = f.cls || ((f.type === 'Policy' || f.eventDriven) ? 'event' : 'daily');   /* v5.2: ACM is daily · v5.7: per-feed class (CHF curve = monthly) */
            const status = hasData ? global.G8DataLoader.staleStatus(lastDate, cls) : 'fail';
            const days = hasData ? global.G8DataLoader.businessDaysSince(lastDate) : null;
            const obs = hasData ? f.series.dates.length : 0;
            cell.innerHTML = `
                <div class="quality-cell-header">
                    <span class="quality-feed-name">${f.label}</span>
                    <span class="quality-status-badge ${status}">${status}</span>
                </div>
                <div class="quality-cell-meta">
                    <div class="quality-meta-row"><span class="quality-meta-label">CCY · Type</span><span class="quality-meta-value">${f.ccy} · ${f.type}</span></div>
                    <div class="quality-meta-row"><span class="quality-meta-label">Source</span><span class="quality-meta-value">${f.source}</span></div>
                    <div class="quality-meta-row"><span class="quality-meta-label">Last obs</span><span class="quality-meta-value">${hasData ? formatDate(lastDate) : '—'}</span></div>
                    <div class="quality-meta-row"><span class="quality-meta-label">Lag · Records</span><span class="quality-meta-value">${days != null ? days + 'bd' : '—'} · ${obs}</span></div>
                </div>`;
            grid.appendChild(cell);
        }
    }

    function updateHeaderStatus(rfrData, billsData, policyData, acmData) {
        let latestDate = null, freshCount = 0, staleCount = 0, failCount = 0, totalCount = 0;
        const allFeeds = [
            ...Object.entries(rfrData).filter(([k]) => k !== 'chpol').map(([_, f]) => ({ series: f.series, cls: f.eventDriven ? 'event' : 'daily' })),
            ...Object.values(billsData).map((f) => ({ series: f.curve ? { dates: f.curve.dates } : null, cls: 'daily' })),
            ...(policyData ? Object.values(policyData).map((f) => ({ series: f.series, cls: 'event' })) : []),
            ...(acmData ? Object.values(acmData).map((f) => ({ series: f.series, cls: 'daily' })) : [])   /* v5.2 */
        ];
        for (const f of allFeeds) {
            totalCount++;
            if (!f.series || f.series.dates.length === 0) { failCount++; continue; }
            const ld = f.series.dates[f.series.dates.length - 1];
            /* v5.2 (audit 2026-09): an effective-dated future row (IORB for Monday) must
               not become the book's LAST UPDATE. */
            const todayIso = new Date().toISOString().slice(0, 10);
            if ((!latestDate || ld > latestDate) && String(ld).slice(0, 10) <= todayIso) latestDate = ld;
            const status = global.G8DataLoader.staleStatus(ld, f.cls);
            if (status === 'fresh') freshCount++;
            else if (status === 'stale') staleCount++;
            else failCount++;
        }
        const lastUpdateEl = document.getElementById('last-update');
        if (lastUpdateEl) lastUpdateEl.textContent = latestDate ? formatDate(latestDate) : '—';
        const statusCountEl = document.getElementById('status-count');
        if (statusCountEl) statusCountEl.textContent = `${freshCount}/${totalCount}`;
        const dotsEl = document.getElementById('status-dots');
        if (dotsEl) {
            let dots = '';
            for (let i = 0; i < freshCount; i++) dots += '<span>●</span>';
            for (let i = 0; i < staleCount; i++) dots += '<span class="dot-stale">●</span>';
            for (let i = 0; i < failCount; i++) dots += '<span class="dot-fail">●</span>';
            dotsEl.innerHTML = dots;
        }
        if (global.G8PublicationHealth) global.G8PublicationHealth.applyHeader();
    }

    // ─────────────────────────────────────────────────────────────────────────
    // INIT
    // ─────────────────────────────────────────────────────────────────────────

    function isVisibleSection(id) {
        const el = document.getElementById(id);
        return !!(el && !(typeof el.closest === 'function' && el.closest('.legacy-hidden')));
    }

    async function init() {
        console.log('[G8 Dashboard v5] Initializing...');
        const wantLegacy = isVisibleSection('chart-rfr') || isVisibleSection('curves-grid') || isVisibleSection('chart-xccy');
        if (wantLegacy) {
            setLoading('chart-rfr');
            setLoading('chart-xccy');
            const cg = document.getElementById('curves-grid');
            if (cg) cg.innerHTML = '<div class="chart-loading">Loading curves</div>';
        }
        setLoading('chart-acm');
        /* B1: §05 retirado; renderQualityGrid ya sale si no hay #quality-grid */
        try {
            if (wantLegacy) {
                const [rfrData, billsData, acmData] = await Promise.all([
                    global.G8DataLoader.loadAllRFR(),
                    global.G8DataLoader.loadAllBills(),
                    global.G8DataLoader.loadACM()
                ]);
                renderRFRChart(rfrData);
                renderCurvesGrid(billsData);
                renderXCCYChart(rfrData, billsData);
                renderACMChart(acmData);
            } else {
                /* U1: #section-rfr, #section-curves y #section-xccy están retiradas (.legacy-hidden).
                   Evita descargar 41 CSVs y renderizar 10 gráficos Plotly ocultos en cada carga. */
                const acmData = await global.G8DataLoader.loadACM();
                renderACMChart(acmData);
            }
            console.log('[G8 Dashboard v5] Render complete');
            console.log('[G8 Dashboard v5] Load stats:', global.G8DataLoader.loadStats);
        } catch (err) {
            console.error('[G8 Dashboard v5] Init failed:', err);
        }
    }

    global.G8Dashboard = { init, renderRFRChart, renderCurvesGrid, renderXCCYChart, renderQualityGrid, renderPolicyChart, renderACMChart, COLORS, CCY_COLOR, VERSION: 'v5.7' };

})(window);
