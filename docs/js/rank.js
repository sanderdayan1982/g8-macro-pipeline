/* RANKINGS OF §01 AND §01-b (order of Sander, 25-dic-2026: «TENER GANADORES Y PERDEDORES O RANKING DE MAS FUERTE A MENOS FUERTE
   DENTRO DE LA SECCION 1 Y 1b»). It only sorts what those two sections already show: no new data, no weighted score, no vote, no signal. */
(function () {
'use strict';
var CCYS = ['USD', 'EUR', 'JPY', 'GBP', 'CAD', 'AUD', 'NZD', 'CHF'];
var GREEN = '#2fbf71', RED = '#e0485a', GREY = '#5d6678', UP = '#c98500', DOWN = '#3987e5', AMBER = '#ff8c42';
var FLAT = 2, LATE = 5, DAY = 86400000, state = { win: '1W', data: null };      /* FLAT: same 2 bp as §01-b */
var COLS = [['nom', '10Y YIELD', 'whose yield rises more than the rest', 1], ['rny', 'RATE PATH', 'what is expected from the central bank', 1],
    ['real', 'REAL 10Y', 'yield after expected inflation', 1], ['tp', 'TERM PREMIUM', 'up is not strength: extra pay asked to hold debt', 0],
    ['be', 'BREAKEVEN', 'expected inflation', 0]];

function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
function iso(d) { d = String(d); return /^\d{8}$/.test(d) ? d.slice(0, 4) + '-' + d.slice(4, 6) + '-' + d.slice(6, 8) : /^\d{4}-\d{2}$/.test(d) ? d + '-28' : d.slice(0, 10); }
function back(d, n) { return new Date(Date.parse(d + 'T00:00:00Z') - n * DAY).toISOString().slice(0, 10); }
function sgn(x, d) { var r = Math.abs(x).toFixed(d); return (+r === 0 ? '' : x > 0 ? '+' : '−') + r; }
function at(series, day) {                       /* last value on or before that day, never older than LATE days */
    for (var i = series.length - 1; i >= 0; i--) {
        var d = iso(series[i].d);
        if (d <= day && isFinite(series[i].v)) return (Date.parse(day) - Date.parse(d)) / DAY > LATE ? null : { v: series[i].v, d: d };
    }
    return null;
}
function lastDay(s) { for (var i = s.length - 1; i >= 0; i--) if (isFinite(s[i].v)) return iso(s[i].d); return null; }

/* Why a currency cannot be compared in a column. Nothing is guessed: it stays out and the reason is written. */
function barred(c, k, d, win) {
    if (c === 'CHF' && (k === 'be' || (k === 'real' && d.cpiMonth))) return 'no inflation-linked bonds';
    if (c === 'GBP' && win === 'NOW' && (k === 'be' || k === 'real')) return 'uses RPI, another inflation index';
    var s = d[k];
    return !s || !s.series || !s.series.length ? 'no data' : s.monthly ? 'monthly data' : '';
}
function isEst(d, k, end) {
    var f = k === 'nom' ? d.est : k === 'tp' || k === 'rny' ? d.estAcm || d.acmNow : d.est || d.estNom;
    if (!f) return false;
    var o = d.official && d.official[k];
    return !(o && o.lastDate && iso(o.lastDate) >= end);
}
function ladder(data, k, win) {
    var out = [], ok = [], newest = '';
    CCYS.forEach(function (c) {
        var d = data[c], why = d ? barred(c, k, d, win) : 'no data';
        if (why) { out.push({ c: c, why: why }); return; }
        var L = lastDay(d[k].series); if (!L) { out.push({ c: c, why: 'no data' }); return; }
        ok.push({ c: c, d: d, last: L }); if (L > newest) newest = L;
    });
    ok = ok.filter(function (r) { if ((Date.parse(newest) - Date.parse(r.last)) / DAY <= LATE) return true; out.push({ c: r.c, why: 'late, data to ' + r.last.slice(5) }); return false; });
    var end = ok.map(function (r) { return r.last; }).sort()[0] || '', from = end && win !== 'NOW' ? back(end, win === '1W' ? 7 : 30) : '';
    ok = ok.filter(function (r) {                   /* one end date and one start date for all: no currency gets an extra day */
        var b = at(r.d[k].series, end), a = from ? at(r.d[k].series, from) : { v: 0, d: '' };
        if (b === null || a === null) { out.push({ c: r.c, why: 'no data on ' + (b === null ? end : from).slice(5) }); return false; }
        r.own = from ? (b.v - a.v) * 100 : b.v; r.used = (a.d ? a.d.slice(5) + ' → ' : '') + b.d.slice(5); r.moved = b.d !== end || a.d !== from; r.est = isEst(r.d, k, end); return true;
    });
    if (ok.length < 6) return { k: k, end: end, from: from, rows: [], out: out };
    var sum = ok.reduce(function (s, r) { return s + r.own; }, 0);
    var rows = ok.map(function (r) { return { c: r.c, own: r.own, rel: r.own - (sum - r.own) / (ok.length - 1), est: r.est, used: r.used, moved: r.moved, long: r.c === 'CAD' && (k === 'real' || k === 'be') }; });
    rows.sort(function (a, b) { return b.rel - a.rel; });
    return { k: k, end: end, from: from, rows: rows, out: out };
}

/* One drawing for both sections. rows: [{c, rel, text, title, est, tag}] already sorted. */
function draw(title, sub, rows, o) {
    var max = Math.max.apply(null, rows.map(function (r) { return Math.abs(r.rel); }).concat([o.flat * 3]));
    var h = '<div class="rk-card"><div class="rk-t">' + title + '</div><div class="rk-s">' + sub + '</div>';
    if (!rows.length) h += '<div class="rk-s">not enough currencies with data</div>';
    rows.forEach(function (r, i) {
        var flat = Math.abs(+r.rel.toFixed(o.dec)) < o.flat, w = Math.max(1, Math.abs(r.rel) / max * 48), col = flat ? GREY : r.rel > 0 ? (o.strength ? GREEN : UP) : (o.strength ? RED : DOWN);
        h += '<div class="rk-r" title="' + esc(r.title || '') + '"><i>' + (i + 1) + '</i><b>' + r.c + '</b><span class="rk-b"><u style="background:' + col + ';width:' + w.toFixed(1) + '%;' +
            (r.rel >= 0 ? 'left:50%' : 'right:50%') + '"></u></span><em>' + r.text + (r.est ? ' <small class="s1-est">EST</small>' : '') + (r.tag ? ' <small>' + r.tag + '</small>' : '') + '</em></div>';
    });
    if (o.out && o.out.length) h += '<div class="rk-o">Not ranked: ' + o.out.map(function (x) { return x.c + ' (' + esc(x.why) + ')'; }).join(', ') + '</div>';
    return h + '</div>';
}

/* Winners and losers, by count and not by score. Of the three that support a currency (yield, rate path, real yield):
   WINNER = two or more up vs the G8 and none down. LOSER = two or more down and none up. A yield that rises mostly by term premium
   is not a winner: it goes to its own box. Less than FLAT bp counts as flat. Each currency falls in one box only. */
function verdict(L) {
    var r = { up: [], down: [], mixed: [], prem: [] };
    CCYS.forEach(function (c) {
        var v = {}; L.forEach(function (l) { l.rows.forEach(function (x) { if (x.c === c) v[l.k] = Math.round(x.rel); }); });
        var s = ['nom', 'rny', 'real'].filter(function (k) { return v[k] !== undefined; }).map(function (k) { return v[k]; });
        if (s.length < 2) { r.mixed.push(c); return; }
        var up = s.filter(function (x) { return x >= FLAT; }).length, down = s.filter(function (x) { return x <= -FLAT; }).length;
        var prem = v.nom >= FLAT && v.tp !== undefined && v.rny !== undefined && v.tp >= FLAT && v.tp > v.rny;
        (prem ? r.prem : up > 1 && !down ? r.up : down > 1 && !up ? r.down : r.mixed).push(c);
    });
    return r;
}
function html(data, win) {
    var L = COLS.map(function (c) { return ladder(data, c[0], win); }), now = win === 'NOW', v = verdict(L);
    function tile(l, a, b, col) { return '<div class="s1-tile"><span>' + l + '</span><b style="font-size:' + (a.length > 5 ? 15 : 20) + 'px;color:' + col + '">' + (a.length ? a.join(' · ') : 'none') + '</b><i>' + b + '</i></div>'; }
    var h = '<div class="s1-head"><b>§01 · RANKING, STRONGEST TO WEAKEST</b><span>' + (now ? 'level today against the other seven' : 'change against the other seven') + ' · context, no vote</span><span class="rk-w">' +
        [['1W', '1 WEEK'], ['1M', '1 MONTH'], ['NOW', 'LEVEL NOW']].map(function (w) { return '<button type="button" data-rkw="' + w[0] + '"' + (w[0] === win ? ' class="on" aria-pressed="true"' : ' aria-pressed="false"') + '>' + w[1] + '</button>'; }).join('') + '</span></div>';
    if (!now) h += '<div class="s1-tiles">' + tile('WINNERS · yields support them', v.up, 'two or more of yield, rate path and real yield up vs the G8, none down', GREEN) +
        tile('LOSERS · yields weigh on them', v.down, 'two or more of the three down vs the G8, none up', RED) + tile('MIXED', v.mixed, 'they do not agree, or barely moved', '#eef1f6') +
        tile('RISING FOR THE WRONG REASON', v.prem, 'yield up vs the G8 mostly from term premium', AMBER) + '</div>';
    h += '<div class="rk-g">' + L.map(function (l, i) {
        var c = COLS[i];
        return draw(c[1], (now ? 'level, highest to lowest' : c[2]) + (l.end ? '<br>' + (l.from ? l.from.slice(5) + ' → ' : 'on ') + l.end.slice(5) : ''), l.rows.map(function (r) {
            return { c: r.c, rel: now ? r.rel * 100 : r.rel, est: r.est, tag: (r.long ? 'LONG' : '') + (r.moved ? (r.long ? ' ' : '') + '*' : ''), text: now ? r.own.toFixed(2) + '%' : sgn(r.rel, 0),
                title: (r.long ? 'Long bond (RRB 2050): Canada has no 10-year inflation-linked bond. ' : '') + (now ? r.c + ' ' + r.own.toFixed(2) + '% · ' + sgn(r.rel * 100, 0) + ' bp against the other seven' : r.c + ' own change ' + sgn(r.own, 0) + ' bp · ' + sgn(r.rel, 0) + ' bp against the others') + (r.moved ? ' · * no value on that exact day, the one before is used: ' + r.used : '') };
        }), { flat: FLAT, dec: 0, strength: c[3], out: l.out });
    }).join('') + '</div>';
    return h + '<div class="rk-s" style="margin:6px 0 14px">' + (now ? 'Number = level in %. Bar = distance to the mean of the others.' : 'Number = its own change minus the mean of the others, in basis points. Pass the mouse to see its own change.') +
        ' Every column uses one start and one end date for all (* = no value on that exact day, the previous one is used; dates under the mouse), so figures can differ a little from the matrix below, where each currency runs to its own last day. Grey = less than ' + FLAT + ' bp: a tie. Sorting only: there is no combined score.</div>';
}
function paint() { var el = document.getElementById('attr-rank'); if (el && state.data) el.innerHTML = html(state.data, state.win); }
function matrix(data) {
    var el = document.getElementById('attr-rank'); if (!el) return;
    state.data = data; paint();
    if (!el.rkOn && el.addEventListener) {
        el.rkOn = true;
        el.addEventListener('click', function (e) { var w = e.target && e.target.getAttribute && e.target.getAttribute('data-rkw'); if (w) { state.win = w; paint(); } });
    }
}

/* §01-b: rows come from its own board (22 sessions). */
function board(rows, flatBp, flatFx) {
    function one(k, title, sub, dec, unit, flat, est) {
        var ok = rows.filter(function (r) { return r[k] !== null && r[k] !== undefined; }).sort(function (a, b) { return b[k] - a[k]; });
        return draw(title, sub, ok.map(function (r) { return { c: r.c, rel: r[k], est: est && r.est[est], text: sgn(dec ? r[k] : Math.round(r[k]), dec) + unit,
            tag: k === 'fxRel' && r.side === 'div' ? '<span class="s1-div">≠</span>' : '', title: r.side === 'div' ? r.c + ': yield and currency on opposite sides of the G8' : '' }; }),
            { flat: flat, dec: dec, strength: 1, out: rows.filter(function (r) { return r[k] === null || r[k] === undefined; }).map(function (r) { return { c: r.c, why: 'no data' }; }) });
    }
    return '<div class="rk-g rk-g2">' + one('fxRel', 'CURRENCY, STRONGEST TO WEAKEST', 'against the other seven, 22 sessions · ≠ its yield says the opposite', 1, '%', flatFx) +
        one('yRel', '10Y YIELD, HIGHEST RISE TO LOWEST', 'against the other seven, 22 sessions, basis points', 0, '', flatBp, 'yRel') + '</div>';
}
var API = { ladder: ladder, verdict: verdict, html: html, matrix: matrix, board: board, COLS: COLS };
if (typeof module !== 'undefined' && module.exports) module.exports = API; else window.G8RANK = API;
})();
