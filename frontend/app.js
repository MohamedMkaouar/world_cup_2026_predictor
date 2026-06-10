/* WC26 Prono Optimizer — frontend */

const matchesEl = document.getElementById('matches');
const statusEl = document.getElementById('status');
const refreshBtn = document.getElementById('refresh');

const fmtPct = p => (p * 100).toFixed(p >= 0.095 ? 0 : 1) + '%';
const fmtVol = v => {
  if (!v) return '';
  if (v >= 1e6) return '$' + (v / 1e6).toFixed(1) + 'M Vol.';
  if (v >= 1e3) return '$' + Math.round(v / 1e3) + 'K Vol.';
  return '$' + Math.round(v) + ' Vol.';
};

function flagImg(code, name) {
  if (!code) {
    const initials = name.split(/\s+/).map(w => w[0]).join('').slice(0, 3).toUpperCase();
    return `<span class="flag-fallback">${initials}</span>`;
  }
  return `<img class="flag" src="https://flagcdn.com/w80/${code}.png"
            srcset="https://flagcdn.com/w160/${code}.png 2x" alt="${name}"
            onerror="this.outerHTML='<span class=\\'flag-fallback\\'>${name.slice(0,3).toUpperCase()}</span>'">`;
}

function savedPoints(id) {
  try { return JSON.parse(localStorage.getItem('pts:' + id)) || {}; } catch { return {}; }
}
function savePoints(id, pts) {
  localStorage.setItem('pts:' + id, JSON.stringify(pts));
}

async function loadMatches(refresh = false) {
  matchesEl.innerHTML = '<div class="loading">Loading World Cup matches from Polymarket…</div>';
  statusEl.textContent = '';
  try {
    const res = await fetch('/api/matches' + (refresh ? '?refresh=true' : ''));
    if (!res.ok) throw new Error((await res.json()).detail || res.statusText);
    const data = await res.json();
    render(data.matches);
    statusEl.textContent = `${data.matches.length} matches · updated ${new Date(data.fetched_at * 1000).toLocaleTimeString()}`;
  } catch (err) {
    matchesEl.innerHTML = `<div class="error-box">Failed to load matches: ${err.message}<br><br>
      <button class="btn btn-ghost" onclick="loadMatches(true)">Retry</button></div>`;
  }
}

function render(matches) {
  if (!matches.length) {
    matchesEl.innerHTML = '<div class="loading">No upcoming matches found on Polymarket.</div>';
    return;
  }
  matchesEl.innerHTML = '';
  let lastDay = '';
  for (const m of matches) {
    const ko = m.kickoff ? new Date(m.kickoff) : null;
    const day = ko ? ko.toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' }) : 'Date TBD';
    if (day !== lastDay) {
      lastDay = day;
      const h = document.createElement('div');
      h.className = 'date-header';
      h.textContent = day;
      matchesEl.appendChild(h);
    }
    matchesEl.appendChild(matchCard(m, ko));
  }
}

function matchCard(m, ko) {
  const card = document.createElement('div');
  card.className = 'match-card';
  card.id = 'card-' + m.id;
  const time = ko ? ko.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' }) : '–';
  const p = m.probs;
  // User-saved edits take priority; otherwise pre-fill from the official MPP quotations.
  const saved = savedPoints(m.id);
  const mppPts = m.mpp_points;
  const pts = {
    win: saved.win ?? (mppPts ? mppPts.win : ''),
    draw: saved.draw ?? (mppPts ? mppPts.draw : ''),
    loss: saved.loss ?? (mppPts ? mppPts.loss : ''),
  };
  const mppBadge = mppPts
    ? `<span class="mpp-badge" title="Official Mon Petit Prono points for this match (win / draw / loss), pre-filled automatically">MPP ${mppPts.win} · ${mppPts.draw} · ${mppPts.loss}</span>`
    : '';

  card.innerHTML = `
    <div class="match-top">
      <div class="match-meta">
        <div class="match-time">${time}</div>
        <div class="match-vol">${fmtVol(m.volume)}</div>
      </div>
      <div class="teams">
        <div class="team home">${flagImg(m.home_flag, m.home)}<span>${m.home}</span></div>
        <div class="vs">VS</div>
        <div class="team away"><span>${m.away}</span>${flagImg(m.away_flag, m.away)}</div>
      </div>
    </div>
    <div class="prob-bar" title="Market-implied probabilities (de-vigged)">
      <div class="prob-seg home" style="flex:${p.home}"><span class="lbl">1</span> ${fmtPct(p.home)}</div>
      <div class="prob-seg draw" style="flex:${p.draw}"><span class="lbl">N</span> ${fmtPct(p.draw)}</div>
      <div class="prob-seg away" style="flex:${p.away}"><span class="lbl">2</span> ${fmtPct(p.away)}</div>
    </div>
    <div class="prono-row">
      <div class="pts-field">
        <label>WIN ${m.home.toUpperCase()} (1)</label>
        <input type="number" step="any" min="0" data-k="win" placeholder="pts" value="${pts.win ?? ''}">
      </div>
      <div class="pts-field">
        <label>DRAW (N)</label>
        <input type="number" step="any" min="0" data-k="draw" placeholder="pts" value="${pts.draw ?? ''}">
      </div>
      <div class="pts-field">
        <label>WIN ${m.away.toUpperCase()} (2)</label>
        <input type="number" step="any" min="0" data-k="loss" placeholder="pts" value="${pts.loss ?? ''}">
      </div>
      <button class="btn btn-primary optimize">Maximize ⚡</button>
    </div>
    ${mppBadge ? `<div class="mpp-row">${mppBadge}<span class="mpp-hint">points pre-filled from your Mon Petit Prono — edit any to override</span></div>` : ''}
    <div class="result-slot"></div>
  `;

  const inputs = [...card.querySelectorAll('input')];
  const btn = card.querySelector('.optimize');
  const slot = card.querySelector('.result-slot');

  const check = () => { btn.disabled = !inputs.every(i => parseFloat(i.value) > 0); };
  inputs.forEach(i => i.addEventListener('input', check));
  check();

  btn.addEventListener('click', async () => {
    const vals = Object.fromEntries(inputs.map(i => [i.dataset.k, parseFloat(i.value)]));
    savePoints(m.id, vals);
    btn.disabled = true;
    btn.textContent = 'Computing…';
    try {
      const res = await fetch('/api/optimize', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          match_id: m.id,
          win_points: vals.win, draw_points: vals.draw, loss_points: vals.loss,
        }),
      });
      if (!res.ok) throw new Error((await res.json()).detail || res.statusText);
      slot.innerHTML = resultHTML(m, await res.json());
    } catch (err) {
      slot.innerHTML = `<div class="result" style="border-color:var(--red)">
        <div class="result-main"><div class="result-info">
          <div class="result-title" style="color:var(--red)">Error</div>
          <div class="result-detail">${err.message}</div>
        </div></div></div>`;
    } finally {
      btn.textContent = 'Maximize ⚡';
      check();
    }
  });

  return card;
}

function outcomeName(m, o) {
  return o === 'home' ? m.home + ' win' : o === 'away' ? m.away + ' win' : 'Draw';
}

function resultHTML(m, r) {
  const best = r.best;
  const op = r.outcome_probs;

  const altRows = r.alternatives.map((c, i) => `
    <tr class="${i === 0 ? 'best' : ''}">
      <td class="sc">${c.score[0]} – ${c.score[1]}</td>
      <td><span class="out-pill ${c.outcome}">${outcomeName(m, c.outcome)}</span></td>
      <td>P(exact) ${fmtPct(c.prob_exact)}</td>
      <td class="ev">${c.ev.toFixed(2)} pts</td>
    </tr>`).join('');

  // 6x6 heatmap, home goals = rows, away goals = columns
  const flat = r.matrix.flat();
  const maxP = Math.max(...flat, 1e-9);
  let heat = '<div class="heat-cell heat-label"></div>';
  for (let a = 0; a < 6; a++) heat += `<div class="heat-cell heat-label">${a}</div>`;
  for (let h = 0; h < 6; h++) {
    heat += `<div class="heat-cell heat-label">${h}</div>`;
    for (let a = 0; a < 6; a++) {
      const p = r.matrix[h][a];
      const alpha = Math.pow(p / maxP, 0.6) * 0.95;
      const picked = h === best.score[0] && a === best.score[1] ? ' picked' : '';
      heat += `<div class="heat-cell${picked}" style="background:rgba(45,155,240,${alpha.toFixed(3)})"
                 title="${m.home} ${h} – ${a} ${m.away}: ${(p * 100).toFixed(1)}%">${(p * 100).toFixed(0)}</div>`;
    }
  }

  const src = r.model.grid_source.startsWith('exact')
    ? 'traded exact-score markets + Poisson tail'
    : 'Poisson model fitted to market prices';

  return `
  <div class="result">
    <div class="result-main">
      <div class="result-score">${best.score[0]} – ${best.score[1]}</div>
      <div class="result-info">
        <div class="result-title">Recommended prediction · <span class="out-pill ${best.outcome}">${outcomeName(m, best.outcome)}</span></div>
        <div class="result-ev">Expected: ${best.ev.toFixed(2)} pts</div>
        <div class="result-detail">
          P(${outcomeName(m, best.outcome)}) ${fmtPct(op[best.outcome])} ·
          P(exact ${best.score[0]}–${best.score[1]}) ${fmtPct(best.prob_exact)}
        </div>
      </div>
    </div>
    <div class="result-extra">
      <div class="alt-table">
        <h4>Top alternatives (expected points)</h4>
        <table>${altRows}</table>
      </div>
      <div class="heat">
        <h4>Score probabilities (%)</h4>
        <div class="heat-grid">${heat}</div>
        <div class="heat-axis">rows: ${m.home} goals · columns: ${m.away} goals</div>
      </div>
    </div>
    <div class="result-foot">
      Model: λ ${m.home} ${r.model.lambda_home} · λ ${m.away} ${r.model.lambda_away} ·
      grid from ${src} · outcome odds anchored to the liquid moneyline ·
      ${r.model.n_constraints} extra market constraints ·
      EV = pts(outcome) × [P(outcome) + P(exact score)]
    </div>
  </div>`;
}

refreshBtn.addEventListener('click', () => loadMatches(true));
loadMatches();
