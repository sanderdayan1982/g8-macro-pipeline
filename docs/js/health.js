/* Publication health is independent of model signals and HTTP reachability. */
(function () {
    'use strict';
    var lastReport = null;
    /* B1 (2026-10-16): ÚNICO dueño de la cabecera de salud. Antes solo escribía si había aviso y el antiguo
       G8DQM (sondeo propio en el navegador) ponía su contador: dos monitores, dos verdades. */
    /* Lot 3 (24 Dec 2026): an issue whose data IS on its expected date and only the last download or calculation
       attempt failed is a RETRY; everything else needs attention. Nothing is hidden: both are counted and listed. */
    var ON_TIME = { CURRENT: 1, NO_PUBLICATION: 1, PENDING_TIME_UNKNOWN: 1, DUE: 1, NOT_MONITORED: 1 };
    var MILD = { LAST_FETCH_FAILED: 1, EXTERNAL_INPUTS_UNVERSIONED: 1, INPUT_VERSION_UNKNOWN: 1, RULE_PROVISIONAL: 1 };
    function isRetry(x) {
        var f = x.flags || [];
        return f.indexOf('LAST_FETCH_FAILED') >= 0 && f.every(function (k) { return MILD[k]; }) && !!ON_TIME[x.state] &&
            !(x.have_max && x.expected_obs && x.have_max < x.expected_obs);
    }
    function split(issues) {
        var retry = (issues || []).filter(isRetry);
        return { retry: retry, attention: (issues || []).filter(function (x) { return retry.indexOf(x) < 0; }) };
    }
    function tr(x) { return window.G8EN ? window.G8EN(x) : x; }
    function applyHeader() {
        var r = lastReport, age = r ? (Date.now() - Date.parse(r.generated_utc)) / 3600000 : NaN;
        var old = !isFinite(age) || age > 80 || age < -0.1;
        var text, color;
        if (old) { text = 'NOT VERIFIED'; color = '#ff8c42'; }
        else if (r.issues.length) {
            var g = split(r.issues);
            text = g.attention.length ? g.attention.length + ' TO CHECK' + (g.retry.length ? ' · ' + g.retry.length + ' RETRY' : '') : g.retry.length + ' RETRY · DATA ON TIME';
            color = g.attention.length ? '#ff5c72' : '#fdb813';
        }
        else if (r.unknown_count) { text = 'PARTLY VERIFIED'; color = '#fdb813'; }
        else if ((r.slow_fallbacks || []).length) { text = 'UP TO DATE · SLOW FALLBACKS'; color = '#fdb813'; }
        else { text = 'UP TO DATE'; color = '#2fbf71'; }
        var count = document.getElementById('status-count'), dots = document.getElementById('status-dots');
        if (count) count.textContent = text;
        if (dots) { dots.textContent = '●'; dots.style.color = color; dots.title = 'See the publication watch (health.json)'; }
    }
    function render(report, now) {
        lastReport = report;
        applyHeader();
        var box = document.getElementById('publication-health');
        if (!box) return;
        box.replaceChildren();
        var age = (now - Date.parse(report.generated_utc)) / 3600000;
        var old = !isFinite(age) || age > 80 || age < -0.1;
        var issues = report.issues || [], groups = split(issues);
        var title = document.createElement('strong');
        title.textContent = old ? 'WATCH NOT UPDATED — freshness cannot be confirmed' :
            issues.length ? 'FRESHNESS: ' + groups.attention.length + ' to check · ' + groups.retry.length + ' with data on time and a failed last attempt' :
            report.unknown_count ? 'FRESHNESS: no delays found · ' + report.unknown_count + ' calendars not confirmed' :
            'FRESHNESS: all expected publications received';
        title.style.color = old || groups.attention.length ? '#ff8c42' : issues.length || report.unknown_count ? '#fdb813' : '#2fbf71';
        box.appendChild(title);
        [['To check: ', groups.attention, function (x) { return x.file + (x.have_max ? ' (last ' + x.have_max + (x.expected_obs && x.have_max < x.expected_obs ? ', expected ' + x.expected_obs : '') + ')' : ' (' + (x.status || x.state) + ')'); }],
         ['Failed last attempt, data on time: ', groups.retry, function (x) { return x.file; }]].forEach(function (g) {
            if (!g[1].length) return;
            var line = document.createElement('p');
            line.textContent = g[0] + g[1].map(g[2]).join(' · ');
            box.appendChild(line);
        });
        var stamp = document.createElement('p');
        stamp.textContent = 'Checked (UTC): ' + (report.generated_utc || 'unknown') +
            ' · Priority: daily → weekly → monthly only as a last resort. Slow fallbacks: ' + (report.slow_fallbacks || []).length + ' · EST is not official data.';
        box.appendChild(stamp);
        var details = document.createElement('details'), summary = document.createElement('summary');
        summary.textContent = 'See sources, observations and the final CTF evaluation';
        details.appendChild(summary);
        var table = document.createElement('table');
        table.className = 'attr-table';
        var rows = [['Source / output', 'State', 'Last observation', 'Expected', 'Publication / fallback', 'Reason / evidence']].concat(
            (report.feeds || []).map(function (x) { return [x.file, x.status, x.have_max || '—', x.expected_obs || 'no exact calendar', (x.publication_frequency || '—') + (x.slow_fallback ? ' · LAST RESORT' : '') + (x.frequency_note ? ' · ' + tr(x.frequency_note) : ''), (tr(x.reason) || '—') + (x.evidence_expires_utc ? ' · Check again before ' + x.evidence_expires_utc : '')]; }));
        rows.forEach(function (r, i) {
            var tr = document.createElement('tr');
            r.forEach(function (value) { var td = document.createElement(i ? 'td' : 'th'); td.textContent = value; tr.appendChild(td); });
            table.appendChild(tr);
        });
        details.appendChild(table); box.appendChild(details);
    }
    async function load() {
        var box = document.getElementById('publication-health');
        try {
            var r = await window.G8NET.fetchAny('https://raw.githubusercontent.com/sanderdayan1982/g8-macro-pipeline/main/data/_ingest/health.json');
            if (!r.ok) throw new Error('health unavailable');
            render(JSON.parse(r.text), Date.now());
        } catch (e) {
            lastReport = null; applyHeader();
            box.textContent = 'WATCH UNAVAILABLE — freshness cannot be confirmed. It retries by itself.';
            box.style.color = '#ff8c42';
        }
    }
    function pollIfVisible() {
        if (document.hidden) return;
        var d = new Date().getDay();
        if (d === 0 || d === 6) return;
        load();
    }
    window.G8PublicationHealth = { render: render, refresh: load, applyHeader: applyHeader };
    document.addEventListener('DOMContentLoaded', function () { load(); setInterval(pollIfVisible, 30 * 60 * 1000); });
})();
