/* §08 — WHO BUYS US DEBT (order of Sander, 25-dic-2026). Reads data/flows/US_DEMAND.json (scripts/fetch_us_demand.py).
   The browser paints and judges the age of the data; it computes no metric. Context only: no vote, no signal, no threshold. */
(function () {
'use strict';
var RAW = 'https://raw.githubusercontent.com/sanderdayan1982/g8-macro-pipeline/main/data/flows/US_DEMAND.json';
var GREEN = '#2fbf71', RED = '#e0485a', GOLD = '#fdb813', WHITE = '#eef1f6', SOFT = '#aeb6c6', LINE = '#6aa7d8';
var DAY = 86400000;

function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
function ok(x) { return typeof x === 'number' && isFinite(x); }
function num(x, d) { return ok(x) ? x.toFixed(d) : '—'; }
function sgn(x, d) { return ok(x) ? (x > 0 ? '+' : x < 0 ? '−' : '') + Math.abs(x).toFixed(d) : '—'; }
function md(s) { return s ? s.slice(5) : '—'; }
function tile(l, v, s, c) {
    return '<div class="mfv-kv"><span class="mfv-kv-lbl">' + l + '</span><span class="mfv-kv-val" style="color:' + (c || WHITE) + '">' + v +
        '</span><span class="mfv-kv-sub">' + s + '</span></div>';
}
function spark(v, w, title) {
    v = (v || []).filter(ok);
    if (v.length < 2) return '—';
    var lo = Math.min.apply(null, v), hi = Math.max.apply(null, v), h = 26, span = hi - lo || 1;
    var p = v.map(function (y, i) { return [3 + i * (w - 6) / (v.length - 1), h - 4 - (y - lo) / span * (h - 8)]; });
    var e = p[p.length - 1];
    return '<svg width="' + w + '" height="' + h + '" viewBox="0 0 ' + w + ' ' + h + '" role="img" aria-label="' + esc(title) + '"><title>' + esc(title) + '</title>' +
        '<polyline fill="none" stroke="' + LINE + '" stroke-width="1.5" points="' + p.map(function (q) { return q[0].toFixed(1) + ',' + q[1].toFixed(1); }).join(' ') + '"/>' +
        '<circle cx="' + e[0].toFixed(1) + '" cy="' + e[1].toFixed(1) + '" r="2.6" fill="' + GOLD + '"/></svg>';
}
function vsAvg(v, a, d, unit) {
    return '<span class="ud-v">' + num(v, d) + unit + '</span> <span class="ud-s">avg ' + num(a, d) + unit + '</span>';
}

/* What is late, by the calendar of each source. One day of grace for a holiday; nothing is hidden and nothing is filled in.
   A date that cannot be read is reported: it never counts as up to date. */
function late(doc, nowMs) {
    var out = [], d = doc.dealers || {}, A = doc.auctions || [];
    function past(ms, what, text) { if (!isFinite(ms)) out.push(what + ': date not readable, cannot be judged'); else if (nowMs > ms) out.push(text); }
    (doc.missing_results || []).forEach(function (x) { out.push(x.tenor + ' auction of ' + x.date + ': result not received'); });
    (doc.next_auctions || []).forEach(function (x) {
        past(Date.parse(x.date + 'T18:00:00Z') + 2 * DAY, x.tenor + ' auction', x.tenor + ' auction of ' + x.date + ': result not received');
    });
    /* Each maturity is sold every month (longest gap since 2023: 37 days). A net for an auction that no list ever named. */
    if (!A.length) out.push('auctions: no data');
    A.forEach(function (a) { past(Date.parse(a.date + 'T18:00:00Z') + 45 * DAY, a.tenor + ' last auction', a.tenor + ': no auction since ' + a.date); });
    if (!d.as_of) out.push('dealer positions: no data');
    else past(Date.parse(d.next_due_utc) + 1.5 * DAY, 'dealer positions', 'dealer positions: newer week published, not received (last ' + d.as_of + ')');
    var q = doc.repo || {};
    if (!q.as_of) out.push('repo tail: no data');
    else past(doc.repo_next_due_utc ? Date.parse(doc.repo_next_due_utc) + DAY : Date.parse(q.as_of + 'T21:30:00Z') + 6.5 * DAY, 'repo tail', 'repo tail: no newer day since ' + q.as_of);
    return out;
}

/* Sold today, result still on its way: normal, not a fault. And what the Treasury took off its calendar before the day. */
function waiting(doc, nowMs) {
    var name = function (x) { return x.tenor.replace('-Year', 'Y') + ' of ' + md(x.date); };
    var w = (doc.next_auctions || []).filter(function (x) { var t = Date.parse(x.date + 'T18:00:00Z'); return nowMs > t && nowMs <= t + 2 * DAY; }).map(name);
    var g = (doc.withdrawn || []).map(name);
    return (w.length ? ' · waiting for the result: ' + w.join(', ') : '') + (g.length ? ' · withdrawn by the Treasury: ' + g.join(', ') : '');
}

function auctions(doc) {
    var h = '<div class="attr-wrap"><table class="attr-table"><thead><tr><th>Auction</th><th>Date</th><th>Size $bn</th><th>Yield %</th>' +
        '<th title="Dollars bid for each dollar sold. Higher = more demand">Bid-to-cover</th>' +
        '<th title="Share taken by indirect bidders: customers, foreign and American, that bid through a dealer or through the New York Fed. The Treasury does not split them">Indirect</th>' +
        '<th title="Share taken by investors that bid on their own, without a dealer">Direct</th>' +
        '<th title="Share left with the primary dealers, who must bid. Higher = fewer buyers other than the dealers">Left with dealers</th>' +
        '<th>Last 13 bid-to-cover</th><th title="STRONGER: bid-to-cover at or above its average AND dealers at or below theirs. WEAKER: both the other way. MIXED: one of each. Average = the 12 previous auctions of the same maturity. Maturity = what was sold that day, even when the Treasury reuses an older bond">vs usual</th></tr></thead><tbody>';
    (doc.auctions || []).forEach(function (a) {
        var c = a.view === 'STRONGER' ? GREEN : a.view === 'WEAKER' ? RED : SOFT;
        h += '<tr><td><span class="attr-ccy">' + esc(a.tenor.replace('-Year', 'Y')) + '</span>' + (a.reopening ? ' <span class="ud-s">reopening</span>' : '') + '</td><td>' + md(a.date) +
            '</td><td>' + num(a.size_bn, 0) + '</td><td>' + num(a.high_yield, 3) + '</td><td>' + vsAvg(a.btc, a.btc_avg, 2, '') + '</td><td>' + vsAvg(a.indirect, a.indirect_avg, 0, '%') +
            '</td><td>' + vsAvg(a.direct, a.direct_avg, 0, '%') + '</td><td>' + vsAvg(a.dealer, a.dealer_avg, 0, '%') + '</td><td>' +
            spark((a.history || []).map(function (x) { return x[1]; }), 110, a.tenor + ' bid-to-cover, last ' + (a.history || []).length + ' auctions') +
            '</td><td style="color:' + c + ';font-weight:700">' + (a.view || 'SHORT HISTORY') + '</td></tr>';
    });
    return h + '</tbody></table></div>';
}

function dealers(doc) {
    var d = doc.dealers || {};
    var h = '<div class="attr-wrap"><table class="attr-table"><thead><tr><th>Bonds held by dealers</th><th>Net $bn</th><th>1 week</th><th>4 weeks</th>' +
        '<th title="Place among the previous weeks (up to 156, three years): share with a smaller position, plus half of the ties. Gold from p90 or up to p10: display only, no rule reads it">vs 3 years</th><th>Last 53 weeks</th></tr></thead><tbody>';
    (d.rows || []).forEach(function (r) {
        var x = ok(r.pctile) && (r.pctile >= 90 || r.pctile <= 10);
        h += '<tr' + (r.bucket === 'TOTAL' ? ' style="border-top:2px solid #2a3547"' : '') + '><td><span class="attr-ccy">' + esc(r.bucket) + '</span></td><td>' + num(r.net_bn, 1) + '</td><td>' + sgn(r.chg1w_bn, 1) +
            '</td><td>' + sgn(r.chg4w_bn, 1) + '</td><td style="color:' + (x ? GOLD : WHITE) + '">' + (ok(r.pctile) ? 'p' + r.pctile : 'SHORT HISTORY') + '</td><td>' +
            spark(r.history, 170, r.bucket + ' net position, last ' + (r.history || []).length + ' weeks') + '</td></tr>';
    });
    return h + '</tbody></table></div>';
}

/* The repo tail (order of Sander, 25 Dec 2026). XCCY shows the middle cost (SOFR−IORB); this is the dearest end, which TradingView does not carry. */
function repo(doc) {
    var q = doc.repo || {};
    if (!q.as_of) return '';
    var high = ok(q.pctile) && q.pctile >= 90;
    return '<div class="attr-wrap"><table class="attr-table"><thead><tr><th>Overnight dollars against Treasuries (repo)</th><th title="The middle rate, New York Fed: half of the dollars were borrowed below it and half above (volume-weighted median)">SOFR</th>' +
        '<th title="One dollar in four was borrowed at this rate or above">Dearest 25%</th><th title="One dollar in a hundred was borrowed at this rate or above">Dearest 1%</th>' +
        '<th title="Dearest 1% minus SOFR, basis points. Wide = the dearest trades pay well above the middle. It does not say who pays it, nor why">TAIL (bp)</th><th>1 week</th><th>Highest in 1 month</th><th>Highest in 1 year</th>' +
        '<th title="Place among the previous 252 sessions: share with a smaller tail, plus half of the ties. Gold from p90: display only, no rule reads it">vs 1 year</th><th>Last 253 sessions</th></tr></thead><tbody>' +
        '<tr><td><span class="attr-ccy">REPO TAIL</span> <span class="ud-s">to ' + md(q.as_of) + '</span></td><td>' + num(q.sofr, 2) + '%</td><td>' + num(q.p75, 2) + '%</td><td>' + num(q.p99, 2) + '%</td>' +
        '<td style="font-weight:700">' + num(q.tail_bp, 0) + '</td><td>' + (q.chg1w_bp === 0 ? '0' : sgn(q.chg1w_bp, 0)) + '</td><td>' + num(q.high1m_bp, 0) + ' <span class="ud-s">' + md(q.high1m_date) + '</span></td><td>' +
        num(q.high1y_bp, 0) + ' <span class="ud-s">' + esc(q.high1y_date) + '</span></td><td style="color:' + (high ? GOLD : WHITE) + '">' + (ok(q.pctile) ? 'p' + q.pctile : 'SHORT HISTORY') + '</td><td>' +
        spark(q.history, 170, 'Repo tail, last ' + (q.history || []).length + ' sessions, basis points') + '</td></tr></tbody></table></div>';
}

function render(doc, nowMs) {
    var A = doc.auctions || [], d = doc.dealers || {}, L = late(doc, nowMs);
    var n = function (v) { return A.filter(function (a) { return a.view === v; }).length; };
    var ten = A.filter(function (a) { return a.tenor === '10-Year'; })[0] || {};
    var tot = (d.rows || []).filter(function (r) { return r.bucket === 'TOTAL'; })[0] || {};
    var ext = (d.rows || []).filter(function (r) { return r.bucket !== 'TOTAL' && ok(r.pctile); }).sort(function (a, b) { return b.pctile - a.pctile; })[0] || {};
    var next = (doc.next_auctions || []).filter(function (x) { return Date.parse(x.date + 'T18:00:00Z') > nowMs; });
    var days = A.map(function (a) { return a.date; }).sort(), last = days[days.length - 1];
    var newer = A.filter(function (a) { return d.as_of && a.date > d.as_of; }).map(function (a) { return a.tenor.replace('-Year', 'Y') + ' of ' + md(a.date); });
    var h = '<div class="dqm-bar" style="margin-bottom:12px"><span class="dqm-ts">auctions ' + esc(last || '—') + ' · dealers ' + esc(d.as_of || '—') + ' (weekly) · repo ' + esc((doc.repo || {}).as_of || '—') + ' (daily) · ' +
        (L.length ? '<span style="color:' + GOLD + ';font-weight:700">TO CHECK</span> ' + esc(L.join(' · ')) : '<span style="color:' + GREEN + ';font-weight:700">UP TO DATE</span>') + esc(waiting(doc, nowMs)) +
        '</span><span class="dqm-ts">read ' + esc((doc.generated_utc || '').replace('T', ' ').slice(0, 16)) + ' UTC</span></div>';
    h += '<div class="uf-grid ud-grid">' +
        tile('Last auction of each maturity', n('STRONGER') + ' stronger', n('MIXED') + ' mixed · ' + n('WEAKER') + ' weaker · of ' + A.length + ' · ' + md(days[0]) + ' to ' + md(last)) +
        tile('10Y auction · ' + md(ten.date), num(ten.btc, 2) + ' ×', 'usual ' + num(ten.btc_avg, 2) + ' · dealers kept ' + num(ten.dealer, 0) + '% (usual ' + num(ten.dealer_avg, 0) + '%)') +
        tile('Dealers hold · all maturities', '$' + num(tot.net_bn, 0) + ' bn', sgn(tot.chg4w_bn, 0) + ' bn in 4 weeks · p' + (ok(tot.pctile) ? tot.pctile : '—')) +
        tile('Fullest shelf', esc(ext.bucket || '—') + (ok(ext.pctile) ? ' · p' + ext.pctile : ''), '$' + num(ext.net_bn, 0) + ' bn · ' + sgn(ext.chg4w_bn, 0) + ' bn in 4 weeks') +
        tile('Next auctions', next.length ? next.slice(0, 3).map(function (x) { return x.tenor.replace('-Year', 'Y'); }).join(' · ') : '—',
            next.length ? next.slice(0, 3).map(function (x) { return md(x.date) + (ok(x.size_bn) ? ' $' + num(x.size_bn, 0) + ' bn' : ''); }).join(' · ') : 'none announced yet') + '</div>';
    h += auctions(doc) + '<div style="height:14px"></div>' + dealers(doc) +
        (newer.length ? '<div class="attr-note">Dealer positions end on ' + md(d.as_of) + '. Later auctions (' + esc(newer.join(', ')) + ') are not in them yet: do not use them to judge who kept those bonds.</div>' : '') +
        '<div style="height:14px"></div>' + repo(doc);
    return h + '<div class="attr-note">How to read it, yield and dollar together: US yields up with weaker auctions, and dealers fuller in a week that already includes them = buyers may be missing, a poor support for the dollar. ' +
        'US yields up with strong auctions does not say why they rose: buyers often come because the yield is already higher. For the reason, look at the rate path and the term premium in §01 and §03. ' +
        'Indirect is a clue to foreign demand, not a measure of it. A dealer position may be hedged. ' +
        'Dealers finance those bonds overnight in the repo market: full shelves and a widening tail together deserve a check in XCCY and RISK, not a conclusion. The tail shows the dearest trades; when everybody pays more, XCCY sees it first in SOFR−IORB. Context only: no vote, no signal.</div>';
}

if (typeof module !== 'undefined' && module.exports) { module.exports = { render: render, late: late }; return; }

async function init() {
    var el = document.getElementById('ud-panel');
    if (!el) return;
    try {
        var r = await window.G8NET.fetchChain([RAW], { corsOk: true });
        if (!r.ok) throw new Error(r.error || 'fetch failed');
        el.innerHTML = render(JSON.parse(r.text), Date.now());
    } catch (e) {
        el.innerHTML = '<div class="attr-err">US_DEMAND.json unreachable — ' + esc(e.message) + '</div>';
    }
}
function boot(n) {
    if ((!window.G8NET || !window.G8NET.fetchChain) && n < 50) { setTimeout(function () { boot(n + 1); }, 120); return; }
    init();
}
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { boot(0); }); else boot(0);
})();
