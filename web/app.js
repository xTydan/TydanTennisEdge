/* TENNISEDGE page. Data: data/index.json (matches, picks, history, report), data/match-<id>.json (one match), data/players.json.
   Chances and prices come from the server run every half an hour; the browser only applies the chosen bookmakers and the tax. */
(() => {
  'use strict';
  const $ = (s, el = document) => el.querySelector(s), view = $('#view');
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const SURF = ['twarda', 'twarda w hali', 'mączka', 'trawa', 'dywan'];
  const ISO = Object.fromEntries('ALB:AL ALG:DZ AND:AD ANG:AO ANT:AG ARG:AR ARM:AM ARU:AW AUS:AU AUT:AT AZE:AZ BAH:BS BAN:BD BAR:BB BDI:BI BEL:BE BEN:BJ BER:BM BIH:BA BLR:BY BOL:BO BOT:BW BRA:BR BRN:BH BUL:BG BUR:BF CAM:KH CAN:CA CGO:CG CHI:CL CHN:CN CIV:CI CMR:CM COD:CD COL:CO CRC:CR CRO:HR CUB:CU CUR:CW CYP:CY CZE:CZ DEN:DK DOM:DO ECU:EC EGY:EG ESA:SV ESP:ES EST:EE ETH:ET FIN:FI FRA:FR GAB:GA GBR:GB GEO:GE GER:DE GHA:GH GRE:GR GUA:GT GUD:GP GUM:GU HAI:HT HKG:HK HON:HN HUN:HU INA:ID IND:IN IRI:IR IRL:IE IRQ:IQ ISL:IS ISR:IL ITA:IT JAM:JM JOR:JO JPN:JP KAZ:KZ KEN:KE KGZ:KG KOR:KR KOS:XK KSA:SA KUW:KW LAO:LA LAT:LV LBA:LY LBN:LB LIE:LI LTU:LT LUX:LU MAD:MG MAR:MA MAS:MY MDA:MD MDV:MV MEX:MX MGL:MN MKD:MK MLT:MT MNE:ME MON:MC MOZ:MZ MRI:MU MYA:MM NAM:NA NCA:NI NED:NL NEP:NP NGR:NG NOR:NO NZL:NZ OMA:OM PAK:PK PAN:PA PAR:PY PER:PE PHI:PH POL:PL POR:PT PUR:PR QAT:QA REU:RE ROU:RO RSA:ZA RUS:RU RWA:RW SEN:SN SGP:SG SIN:SG SLO:SI SMR:SM SRB:RS SRI:LK SUD:SD SUI:CH SVK:SK SWE:SE SYR:SY TAN:TZ THA:TH TOG:TG TPE:TW TTO:TT TRI:TT TUN:TN TUR:TR UAE:AE UGA:UG UKR:UA URU:UY USA:US UZB:UZ VEN:VE VIE:VN ZAM:ZM ZIM:ZW'.split(' ').map(x => x.split(':')));
  const REGION = (() => { try { return new Intl.DisplayNames(['pl'], { type: 'region' }); } catch { return null; } })();
  const country = c => { try { return ISO[c] && REGION ? REGION.of(ISO[c]) : c || ''; } catch { return c; } };
  let D = null, PLAYERS = null;
  const detail = new Map(), ui = { sex: '', priced: false, value: false, q: '', hist: 'value', calc: {}, list: 0, duel: [null, null], surf: 0 };
  const cfg = { tax: true, books: null };
  try { Object.assign(cfg, JSON.parse(localStorage.getItem('tennisedge') || '{}')); } catch { /* private window */ }
  const keepCfg = () => { try { localStorage.setItem('tennisedge', JSON.stringify(cfg)); } catch { /* private window */ } };

  // ---------------------------------------------------------------- numbers and words
  const pl = (v, d = 0) => v == null || !isFinite(v) ? '–' : v.toLocaleString('pl-PL', { minimumFractionDigits: d, maximumFractionDigits: d });
  const pct = (v, d = 0) => v == null || !isFinite(v) ? '–' : pl(v * 100, d) + '%';
  const sign = (v, s) => (v > 0 ? '+' : v < 0 ? '−' : '') + s;
  const spct = (v, d = 1) => v == null || !isFinite(v) ? '–' : sign(Math.round(v * 1000) / 1000, pct(Math.abs(v), d));
  const signed = (v, d = 1) => v == null ? '–' : sign(+v.toFixed(d), pl(Math.abs(v), d));
  const odds = v => v == null || !isFinite(v) ? '–' : v >= 20 ? v.toFixed(0) : v.toFixed(2);
  const plural = (n, a, b, c) => n === 1 ? a : n % 10 >= 2 && n % 10 <= 4 && !(n % 100 >= 12 && n % 100 <= 14) ? b : c;
  const time = t => new Date(t).toLocaleTimeString('pl-PL', { hour: '2-digit', minute: '2-digit' });
  const dmy = t => new Date(t).toLocaleDateString('pl-PL', { day: 'numeric', month: 'short' });
  const ymd = t => { const d = new Date(t); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
  const dayOf = m => m.starts ? ymd(m.starts) : m.day;
  const ago = t => { const m = Math.max(0, Math.round((Date.now() - new Date(t)) / 60000)); return m < 1 ? 'przed chwilą' : m < 60 ? m + ' min temu' : m < 2880 ? Math.round(m / 60) + ' godz. temu' : Math.round(m / 1440) + ' dni temu'; };
  function dayName(d) {
    const x = new Date(d + 'T12:00:00'), full = x.toLocaleDateString('pl-PL', { weekday: 'long', day: 'numeric', month: 'long' }), n = Math.round((x - new Date(ymd(Date.now()) + 'T12:00:00')) / 864e5);
    const near = { '-1': 'Wczoraj', 0: 'Dziś', 1: 'Jutro' }[n]; return near ? [near, full] : [full[0].toUpperCase() + full.slice(1), ''];
  }
  const last = n => { const w = String(n).split(' '); return w.length > 1 ? w.slice(1).join(' ') : n; };

  // ---------------------------------------------------------------- picks under the chosen rules
  const polish = () => Object.keys(D.books).filter(k => D.books[k].polish);
  const mine = () => { const all = polish(), some = (cfg.books || all).filter(k => all.includes(k)); return some.length ? some : all; };
  const tax = () => cfg.tax ? D.rules.tax : 0;
  const open = m => m.state === 'pre' && (!m.starts || new Date(m.starts) > Date.now());
  function livePicks() {
    const by = new Map(D.matches.map(m => [m.mid, m]));
    const list = D.matches.filter(open).map(m => Rules.pick(m, mine(), tax(), D.rules)).filter(Boolean).map(p => ({ ...p, m: by.get(p.mid) }));
    return Rules.shareOut(list, p => dayOf(p.m), D.rules).sort((a, b) => b.ev - a.ev);
  }
  const best = (m, side) => { const v = m.odds.filter(q => mine().includes(q.book)).map(q => q['k' + side]); return v.length ? Math.max(...v) : null; };

  /* the market's price with the bookmaker's margin taken out: from Pinnacle (the lowest margin), else Unibet, else the average of the Polish ones */
  const margin = q => 1 / q.k1 + 1 / q.k2 - 1;
  function net(m) {
    const one = ['pinnacle', 'unibet'].map(k => m.odds.find(q => q.book === k)).find(Boolean), from = one ? [one] : m.odds;
    if (!from.length) return null;
    const p = 1 / (1 + Math.exp(-from.reduce((n, q) => n + Math.log(q.k2 / q.k1), 0) / from.length));
    return { k1: 1 / p, k2: 1 / (1 - p), rough: !one, from: one ? D.books[one.book].name : 'średnia polskich' };
  }
  const netOdds = (n, side) => n ? (n.rough ? '~' : '') + odds(n['k' + side]) : '–';

  // ---------------------------------------------------------------- small pieces
  const court = s => `<span class="court s${s}" title="${SURF[s]}"><svg viewBox="0 0 17 26" aria-hidden="true"><path d="M2.500 2.500h12v21h-12zM2.500 13h12M4.700 2.500v21M12.300 2.500v21M4.700 8h7.600M4.700 18h7.600M8.500 8v10"/></svg></span>`;
  const chip = (v, val, title = '') => v == null ? '<span class="odds none">–</span>' : `<span class="odds${val ? ' val' : ''}"${title ? ` title="${esc(title)}"` : ''}>${odds(v)}</span>`;
  const head = (title, lead = '') => `<div class="top"><h1>${title}<em>.</em></h1>${lead ? `<p class="lead">${lead}</p>` : ''}</div>`;
  const stat = (label, value, small) => `<div class="stat"><span>${label}</span><strong>${value}</strong><small>${small}</small></div>`;
  const empty = (a, b) => `<div class="card empty"><strong>${a}</strong>${b}</div>`;
  const seg = (name, value, items, label) => `<div class="seg" role="group" aria-label="${label}">${items.map(([k, n]) => `<button data-${name}="${k}" class="${String(value) === String(k) ? 'on' : ''}" aria-pressed="${String(value) === String(k)}">${n}</button>`).join('')}</div>`;
  const place = m => [m.women ? 'kobiety' : 'mężczyźni', SURF[m.surf], country(m.nation)].filter(Boolean).join(', ');

  // ---------------------------------------------------------------- list of matches
  function row(m, value) {
    const fav = m.model >= .5 ? 1 : 2, p = s => s === 1 ? m.model : 1 - m.model, q = s => m.market == null ? null : s === 1 ? m.market : 1 - m.market;
    const clean = cfg.net ? net(m) : null, over = m.state === 'post' || m.state === 'void', won = m.result == null ? 0 : m.result ? 1 : 2;
    const who = s => `<span class="${over ? (won === s ? 'won' : '') : fav === s ? 'fav' : ''}"><b>${esc(m['name' + s])}</b><i>${esc(m['nat' + s] || '')}</i>${m['seed' + s] ? `<em title="rozstawienie">${m['seed' + s]}</em>` : ''}</span>`;
    const when = `<span class="when"><b>${m.starts ? time(m.starts) : '–'}</b><small>${m.state === 'in' ? 'trwa lub czeka na wynik' : esc(m.round || '')}</small></span>`;
    const chance = `<span>${[1, 2].map(s => `<span class="pc${fav === s ? ' fav' : ''}">${pct(p(s))}</span>`).join('')}</span>`;
    const body = over ? `${when}<span class="who2">${who(1)}${who(2)}</span>${chance}<span class="res"><span class="sc">${m.state === 'void' ? 'nie odbył się' : esc(m.score) + (m.ret ? ' krecz' : '')}</span><span>${m.state === 'void' ? '' : `<span class="tag ${won === fav ? 'won">trafiony' : 'lost">nietrafiony'}</span>`}</span></span>`
      : `${when}<span class="who2">${who(1)}${who(2)}</span>${chance}
        <span class="wide">${[1, 2].map(s => `<span class="ref">${pct(q(s))}</span>`).join('')}</span><span class="wide">${[1, 2].map(s => `<span class="ref">${odds(m['sharp' + s])}</span>`).join('')}</span>
        <span>${[1, 2].map(s => cfg.net ? `<span class="odds net${m.state === 'pre' && clean ? '' : ' none'}">${m.state === 'pre' ? netOdds(clean, s) : '–'}</span>` : chip(m.state === 'pre' ? best(m, s) : null, value && value.side === s)).join('')}</span><span class="wide">${[1, 2].map(s => `<span class="val">${value && value.side === s ? spct(value.ev, 0) : ''}</span>`).join('')}</span>`;
    return m.detail ? `<a class="m${over ? ' over' : ''}" href="#/mecz/${m.mid}">${body}</a>` : `<div class="m${over ? ' over' : ''}">${body}</div>`;
  }
  const norm = s => String(s).normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/ł/g, 'l').toLowerCase();

  function pageMatches() {
    const picks = new Map(livePicks().map(p => [p.mid, p])), next = D.matches.filter(m => m.state === 'pre'), priced = next.filter(m => m.odds.length), r = D.report.recent, h = tally(settled());
    let out = head('Mecze ITF', 'Szansa każdego zawodnika policzona z całej sieci wyników, obok kursów bukmacherów.');
    out += `<div class="stats">${stat('Nadchodzące mecze', next.length, `${priced.length} z kursami`)}${stat('Typy z value', picks.size, cfg.tax ? 'po podatku 12%' : 'bez podatku')}${stat('Trafieni zwycięzcy', pct(r.model.accuracy, 1), `test na ${pl(r.model.matches)} meczach`)}${h.n ? stat('Wynik typów', spct(h.roi), `${h.n} ${plural(h.n, 'typ', 'typy', 'typów')}, stawka 1 j.`) : stat('Wynik typów', '–', 'pierwsze rozliczenia po meczach')}</div>`;
    out += `<div class="tools">${seg('sex', ui.sex, [['', 'Wszyscy'], ['0', 'Mężczyźni'], ['1', 'Kobiety']], 'Płeć')}<label class="check"><input type="checkbox" id="priced"${ui.priced ? ' checked' : ''}>Z kursem</label><label class="check"><input type="checkbox" id="net"${cfg.net ? ' checked' : ''}>Kursy bez marży</label><label class="check"><input type="checkbox" id="value"${ui.value ? ' checked' : ''}>Tylko value</label><input type="search" id="q" placeholder="Zawodnik lub turniej" aria-label="Szukaj zawodnika lub turnieju" value="${esc(ui.q)}"></div>`;
    view.innerHTML = out + '<div id="list"></div>'; listMatches(picks);
  }
  function listMatches(picks = new Map(livePicks().map(p => [p.mid, p]))) {
    const fit = m => (ui.sex === '' || String(m.women) === ui.sex) && (!ui.q || norm(m.name1 + ' ' + m.name2 + ' ' + m.event + ' ' + country(m.nation)).includes(norm(ui.q))) && (!ui.priced || m.odds.length) && (!ui.value || picks.has(m.mid));
    const all = D.matches.filter(fit), block = (list, over) => {
      const events = new Map(); list.forEach(m => { const k = m.event + '|' + m.women; if (!events.has(k)) events.set(k, []); events.get(k).push(m); });
      return `<div class="cols"><span></span><span></span><span>Model</span>${over ? '<span></span>' : '<span class="wide">Rynek</span><span class="wide">Pinnacle</span><span>' + (cfg.net ? 'Bez marży' : 'Kurs') + '</span><span class="wide">Zysk</span>'}</div>`.replace('class="cols"', over ? 'class="cols m over" style="padding-top:0;padding-bottom:0"' : 'class="cols"') +
        [...events.values()].map(ms => `<section class="event"><header class="ehead">${court(ms[0].surf)}<div><h3>${esc(ms[0].event)}</h3><p>${esc(place(ms[0]))}</p></div></header>${ms.map(m => row(m, picks.get(m.mid))).join('')}</section>`).join('');
    };
    const active = all.filter(m => m.state === 'pre' || m.state === 'in'), over = all.filter(m => m.state === 'post' || m.state === 'void').reverse(), days = [...new Set(active.map(dayOf))].sort();
    let h = '';
    for (const d of days) { const [a, b] = dayName(d); h += `<div class="day"><h2>${a}</h2><span>${b}</span></div>` + block(active.filter(m => dayOf(m) === d), false); }
    if (!active.length) h += '<div style="margin-top:16px">' + (D.matches.length && (ui.q || ui.value || ui.priced || ui.sex) ? empty('Nic nie pasuje do filtrów', ui.value ? 'Teraz żaden typ nie jest dość pewny. Nowe kursy pojawiają się zwykle wieczorem dzień przed meczem.' : 'Zmień nazwisko, turniej albo wyłącz filtr.') : empty('Brak meczów w drabinkach', 'Prognozy pojawią się razem z losowaniem kolejnych turniejów.')) + '</div>';
    if (over.length) h += `<div class="day"><h2>Zakończone</h2><span>prognoza sprzed meczu i wynik, ostatnie dwie doby</span></div>` + block(over.slice(0, 120), true);
    $('#list').innerHTML = h;
  }

  // ---------------------------------------------------------------- one match
  const more = ([first, p], l) => { const i = l - first; return i < 0 ? 1 : i >= p.length ? 0 : p[i] / 1000; };
  async function pageMatch(id) {
    if (!detail.has(id)) {
      view.innerHTML = '<div class="loading">Wczytuję mecz…</div>';
      try { detail.set(id, await getJson(`data/match-${id}.json`)); } catch { view.innerHTML = '<a class="back" href="#/">← Mecze</a>' + empty('Nie ma już danych tego meczu', 'Szczegóły są dostępne od losowania do dwóch dni po meczu.'); return; }
      if (route()[1] !== id) return;
    }
    const d = detail.get(id), m = { ...d, ...(D.matches.find(x => String(x.mid) === id) || {}) }, value = open(m) ? Rules.pick(m, mine(), tax(), D.rules) : null, fav = m.model >= .5 ? 1 : 2, [A, B] = d.players, over = m.state === 'post';
    const side = (p, s) => `<div class="${fav === s ? 'fav' : ''}"><h2>${esc(p.name)}</h2><p>${[country(p.nation), m['seed' + s] ? 'nr ' + m['seed' + s] : ''].filter(Boolean).join(', ')}</p><div class="big">${pct(s === 1 ? m.model : 1 - m.model)}</div></div>`;
    const fair = s => { const p = m.fair == null ? (s === 1 ? m.model : 1 - m.model) : s === 1 ? m.fair : 1 - m.fair; return odds(1 / p); };
    let h = `<a class="back" href="#/">← Mecze</a><div class="card" style="margin-top:12px"><div class="meta">${court(m.surf)}<div><b>${esc(m.event)}</b><p class="sub">${esc([m.round, place(m)].filter(Boolean).join(', '))}</p></div><span class="right">${m.state === 'in' ? '<span class="tag live">trwa lub czeka na wynik</span>' : over ? `<span class="tag">koniec: ${esc(m.score)}</span>` : m.starts ? `<b class="num">${dmy(m.starts)}, ${time(m.starts)}</b>` : '<span class="dim">godzina jeszcze nieznana</span>'}</span></div>
      <div class="duel">${side(A, 1)}${side(B, 2)}</div><div class="split"><i class="${fav === 1 ? 'fav' : ''}" style="width:${m.model * 100}%"></i><i class="${fav === 2 ? 'fav' : ''}" style="flex:1"></i></div>
      <div class="facts"><div><span>Rynek</span><b>${m.market == null ? 'brak kursów' : pct(m.market) + ' / ' + pct(1 - m.market)}</b></div><div><span>Model z rynkiem</span><b>${m.fair == null ? '–' : pct(m.fair) + ' / ' + pct(1 - m.fair)}</b></div><div><span>Uczciwe kursy</span><b>${fair(1)} / ${fair(2)}</b></div><div><span>Szansa na 2:0</span><b>${pct(d.sets[0])} / ${pct(d.sets[3])}</b></div></div>
      ${m.state !== 'pre' ? '<p class="note">Prognoza z ostatniej chwili przed meczem. W trakcie gry się nie zmienia.</p>' : ''}${(m.new || []).some(Boolean) ? `<p class="note warn">${[A, B].filter((_, i) => m.new[i]).map(p => esc(p.name)).join(' i ')}: mniej niż ${D.rules.matches} meczów w bazie. Taka prognoza jest mało pewna, więc typu tu nie będzie.</p>` : m.wait && m.state === 'pre' ? '<p class="note">Nie ma jeszcze kursu Pinnacle. Na turniejach ATP, WTA i challengerach typ może pojawić się dopiero z nim.</p>' : ''}</div>`;
    if (value) h += `<div style="height:16px"></div>` + pickCard({ ...value, m });
    h += offers(m, value) + `<div class="grid"><div class="stack">${reasons(d, A, B)}${lines(d, m)}</div><div class="stack">${compare(A, B, m)}${meetings(d, A, B, m.women)}</div></div><div class="grid">${lastGames(A)}${lastGames(B)}</div>`;
    view.innerHTML = h;
  }
  function offers(m, value) {
    if (m.state !== 'pre') return '';
    if (!m.odds.length) return `<div class="card empty"><strong>Nikt jeszcze nie wystawił kursów na ten mecz</strong>Zwykle pojawiają się wieczorem dzień wcześniej. Strona sprawdza je co pół godziny.</div>`;
    const ev = (q, s) => { const b = D.books[q.book], p = s === 1 ? m.fair : 1 - m.fair; return p * q['k' + s] * (1 - (b.polish ? tax() : 0)) - 1; };
    return `<div class="card"><h3>Kursy</h3><p class="sub">Pierwszy wiersz to szansa według rynku po odjęciu marży. Niżej obok kursu średni zysk z 1 zł przy uczciwej szansie${cfg.tax ? ', u polskich bukmacherów po podatku 12%' : ', bez podatku'}.</p><div class="scroll"><table><thead><tr><th>Bukmacher</th><th>${esc(last(m.name1))}</th><th>${esc(last(m.name2))}</th></tr></thead><tbody><tr class="clean"><td><b>Bez marży</b><small>${net(m).rough ? 'średnia polskich, przybliżone' : 'z kursu ' + net(m).from}</small></td>${[1, 2].map(s => `<td><span class="odds net">${netOdds(net(m), s)}</span> <span class="by dim">${pct(1 / net(m)['k' + s], 1)}</span></td>`).join('')}</tr>${Object.keys(D.books).map(k => m.odds.find(q => q.book === k)).filter(Boolean).map(q => `<tr><td><b>${D.books[q.book].name}</b><small>marża ${pct(margin(q), 1)}${D.books[q.book].polish ? '' : ', do porównania'}</small></td>${[1, 2].map(s => { const v = value && value.side === s && value.book === q.book, e = ev(q, s); return `<td>${chip(q['k' + s], v)} <span class="by ${e > 0 ? 'pos' : 'dim'}">${spct(e)}</span></td>`; }).join('')}</tr>`).join('')}</tbody></table></div></div>`;
  }
  function reasons(d, A, B) {
    const r = Object.entries(d.reasons), top = Math.max(1, ...r.map(([, v]) => Math.abs(v)));
    return `<div class="card"><h3>Skąd ta prognoza</h3><p class="sub">Co przesuwa szansę w stronę którego zawodnika i jak mocno.</p><div class="whead"><span></span><span><span>${esc(last(A.name))}</span><span>${esc(last(B.name))}</span></span></div>${r.map(([n, v]) => { const w = Math.abs(v) / top * 48; return `<div class="why"><span>${esc(n)}</span><span class="axis" role="img" aria-label="${esc(n)}: ${Math.abs(v) < .02 ? 'bez znaczenia' : 'na korzyść: ' + esc((v > 0 ? A : B).name)}"><i class="${v > 0 ? 'l' : ''}" style="${v > 0 ? 'right' : 'left'}:50%;width:${w}%"></i></span></div>`; }).join('')}</div>`;
  }
  function compare(A, B, m) {
    const line = (label, a, b, f, high = true) => `<div class="cmp"><b class="${a == null || b == null || (a > b) === high || a === b ? '' : 'dim'}">${f(a)}</b><span>${label}</span><b class="${a == null || b == null || (b > a) === high || a === b ? '' : 'dim'}">${f(b)}</b></div>`;
    const bal = x => x[0] + x[1] ? x[0] / (x[0] + x[1]) : null, two = (label, a, b) => { const x = bal(a), y = bal(b), t = v => v[0] + '–' + v[1]; return `<div class="cmp"><b class="${x >= y ? '' : 'dim'}">${t(a)}</b><span>${label}</span><b class="${y >= x ? '' : 'dim'}">${t(b)}</b></div>`; };
    const surf = m.surf === 2 ? 'clay' : 'hard', num = v => v == null ? '–' : pl(v), rest = v => v == null ? '–' : v > 60 ? '60+' : String(v);
    return `<div class="card"><h3>Porównanie</h3><p class="sub">Rating jak w szachach: 400 punktów przewagi to szansa ok. 10 do 1.</p><div style="margin-top:8px"><div class="cmp names"><b>${esc(A.name)}</b><b>${esc(B.name)}</b></div>${line(m.surf === 2 ? 'Rating na mączce' : 'Rating na twardej', A.rating[surf], B.rating[surf], num)}${line(m.surf === 2 ? 'Rating na twardej' : 'Rating na mączce', A.rating[surf === 'clay' ? 'hard' : 'clay'], B.rating[surf === 'clay' ? 'hard' : 'clay'], num)}${two('Bilans, 12 miesięcy', A.year, B.year)}${two('Na tej nawierzchni', A.surface, B.surface)}${line('Punkty wygrane przy serwisie', A.serve, B.serve, v => pct(v))}${line('Punkty wygrane przy returnie', A.ret, B.ret, v => pct(v))}${line('Dni od ostatniego meczu', A.rest, B.rest, rest)}${line('Gemy w ostatnich 7 dniach', A.week, B.week, num, false)}</div></div>`;
  }
  const meetings = (d, A, B, women) => `<div class="card"><h3>Mecze bezpośrednie</h3>${d.meetings.length ? `<p class="sub">${esc(last(A.name))} ${d.meetings.filter(x => x[1]).length}:${d.meetings.filter(x => !x[1]).length} ${esc(last(B.name))}</p><div class="scroll"><table class="last"><tbody>${d.meetings.map(([day, won, sc, ev, s]) => `<tr><td><span class="name"><b>${esc(won ? A.name : B.name)}</b><small><i class="swatch s${s}"></i>${esc(ev)}, ${dmy(day + 'T12:00')} ${day.slice(0, 4)}</small></span></td><td>${esc(sc)}</td></tr>`).join('')}</tbody></table></div>` : `<p class="sub">Jeszcze ze sobą nie ${women ? 'grały' : 'grali'}.</p>`}</div>`;
  const lastGames = p => `<div class="card"><h3>${esc(p.name)}: ostatnie mecze</h3>${p.last.length ? `<div class="scroll"><table class="last wrap"><tbody>${p.last.map(([day, won, opp, sc, ev, s, ret]) => `<tr><td><span style="display:flex;gap:10px;align-items:center"><span class="dot${won ? '' : ' l'}" title="${won ? 'wygrana' : 'porażka'}">${won ? 'W' : 'P'}</span><span class="name"><b>${esc(opp)}</b><small><i class="swatch s${s}"></i>${esc(ev)}, ${dmy(day + 'T12:00')}</small></span></span></td><td>${esc(sc)}${ret ? '<small>krecz</small>' : ''}</td></tr>`).join('')}</tbody></table></div>` : '<p class="sub">Brak meczów w bazie.</p>'}</div>`;

  function lines(d, m) {
    const middle = ([first, p]) => first + p.findIndex(x => x < 500), c = ui.calc[d.mid] ??= { kind: 'total', line: { total: middle(d.total) - .5, hcp: .5 - middle(d.margin) } };
    const kinds = { total: 'Suma gemów', hcp: 'Handicap gemowy: ' + last(m.name1) }, s = d.sets;
    return `<div class="card"><h3>Sety i gemy</h3><div class="scroll" style="margin-bottom:0;padding-bottom:0"><table><thead><tr><th></th><th>2:0</th><th>2:1</th><th>1. set</th></tr></thead><tbody><tr><td><b>${esc(last(m.name1))}</b></td><td>${pct(s[0])}</td><td>${pct(s[1])}</td><td>${pct(d.first)}</td></tr><tr><td><b>${esc(last(m.name2))}</b></td><td>${pct(s[3])}</td><td>${pct(s[2])}</td><td>${pct(1 - d.first)}</td></tr></tbody></table></div>
      <h3 style="margin-top:20px">Twoja linia</h3><p class="sub">Uczciwy kurs na sumę gemów i handicap u dowolnego bukmachera.${d.short ? ' Zamiast 3. seta gra się tu tie-break do 10, liczony jako jeden gem.' : ''}</p>
      <div class="calc" data-calc="${d.mid}"><select aria-label="Rodzaj zakładu" data-k="kind">${Object.entries(kinds).map(([k, n]) => `<option value="${k}"${k === c.kind ? ' selected' : ''}>${esc(n)}</option>`).join('')}</select><button class="step" data-step="-1" aria-label="Mniej">−</button><input type="text" inputmode="text" data-k="line" aria-label="Linia" value="${c.line[c.kind]}"><button class="step" data-step="1" aria-label="Więcej">+</button></div><div class="answers" data-answers>${answers(d, m, c)}</div></div>`;
  }
  function answers(d, m, c) {
    const l = c.line[c.kind], whole = l === Math.floor(l), hl = v => (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v);
    let over, under, names;
    if (c.kind === 'total') { over = more(d.total, Math.floor(l)); under = 1 - more(d.total, whole ? l - 1 : Math.floor(l)); names = ['Powyżej ' + l, 'Poniżej ' + l]; }
    else { const x = -l; over = more(d.margin, Math.floor(x)); under = 1 - more(d.margin, whole ? x - 1 : Math.floor(x)); names = [`${last(m.name1)} ${hl(l)}`, `${last(m.name2)} ${hl(-l)}`]; }
    return [[names[0], over, under], [names[1], under, over]].map(([n, p, q], i) => `<div class="${(i ? p > q : p >= q) ? 'lead2' : ''}"><span>${esc(n)}</span><b>${pct(p, 1)}</b><small>uczciwy kurs ${p > .001 ? odds(1 + q / p) : '–'}</small></div>`).join('') + (over + under < .9985 ? `<p class="sub" style="grid-column:1/-1">Dokładnie tyle: ${pct(1 - over - under, 1)}, zwrot stawki.</p>` : '');
  }

  // ---------------------------------------------------------------- picks
  const settings = () => `<div class="card how"><div><b>Podatek</b>${seg('tax', cfg.tax ? 1 : 0, [[1, 'z podatkiem 12%'], [0, 'bez podatku']], 'Podatek')}</div><div><b>Moi bukmacherzy</b>${polish().map(k => `<label class="check"><input type="checkbox" data-book="${k}"${mine().includes(k) ? ' checked' : ''}>${D.books[k].name}</label>`).join('')}</div></div>`;
  function pickCard(p) {
    const m = p.m, who = m['name' + p.side], wild = p.ev > .5;
    const others = Object.keys(D.books).map(k => m.odds.find(q => q.book === k)).filter(q => q && q.book !== p.book);
    return `<article class="card pick"><div><p class="what">Wygra ${esc(who)}</p><p class="where"><a href="#/mecz/${m.mid}">${esc(m.name1)} – ${esc(m.name2)}</a><br>${esc(m.event)}, ${SURF[m.surf]}${m.starts ? `, ${dayName(dayOf(m))[0].toLowerCase()} ${time(m.starts)}` : ''}</p></div>
      <div class="price"><b>${odds(p.odds)}</b><small>${D.books[p.book].name}</small></div>
      <div class="row3 num"><div><span>Zysk</span><b class="pos">${spct(p.ev)}</b></div><div><span>Model</span><b>${pct(p.model)}</b></div><div><span>Rynek</span><b>${pct(p.market)}</b></div><div><span>Razem</span><b>${pct(p.fair)}</b></div><div><span>Stawka</span><b>${pl(p.units, 1)} j.</b></div></div>
      ${wild ? '<p class="note warn" style="grid-column:1/-1;margin-top:8px">Ten kurs jest podejrzanie wysoki. Sprawdź u bukmachera, czy to na pewno ten mecz i czy nikt się nie wycofał.</p>' : ''}
      <div class="go"><span class="offers"><span>Warto do kursu <b>${odds(Math.ceil(p.limit * 100) / 100)}</b></span><span>Bez marży <b class="num">${netOdds(net(m), p.side)}</b> (${net(m).from})</span>${others.map(q => `<span>${D.books[q.book].name} <b class="num">${odds(q['k' + p.side])}</b></span>`).join('')}</span><a class="btn" href="${esc(D.books[p.book].url)}" target="_blank" rel="noopener">Otwórz ${D.books[p.book].name}</a></div></article>`;
  }
  function pagePicks() {
    const list = livePicks(), r = D.rules, w = D.report.bets || [];
    view.innerHTML = head('Typy z value', 'Kursy wyższe, niż wynika z uczciwej szansy.' + (list.length ? ` Teraz ${list.length} ${plural(list.length, 'typ', 'typy', 'typów')}, razem ${pl(list.reduce((n, p) => n + p.units, 0), 0)} j.` : '')) + settings() + (list.length ? list.map(pickCard).join('') : empty('Teraz żaden typ nie jest dość pewny', cfg.tax ? 'Podatek 12% zjada większość okazji. Najwięcej typów jest wieczorem, gdy bukmacherzy wystawiają kursy na następny dzień.' : 'Najwięcej typów jest wieczorem, gdy bukmacherzy wystawiają kursy na następny dzień.')) +
      `<p style="margin:14px 2px"><a href="#/historia"><b>Historia typów →</b></a></p><div class="card"><h3>Jak powstaje typ</h3><ol class="steps"><li><div><b>Uczciwa szansa („Razem”)</b><p>Model połączony z rynkiem. Im dalej do meczu, tym więcej waży model, bo kursy dopiero się układają; tuż przed startem więcej wie rynek.</p></div></li><li><div><b>Zysk</b><p>Średni wynik zakładu za 1 zł stawki, gdyby uczciwa szansa była dokładna. Pojedynczy typ wciąż często przegrywa.</p></div></li><li><div><b>Podatek</b><p>Polscy bukmacherzy odliczają 12% od każdej stawki, więc kurs 2.00 działa jak 1.76. Przełącz na „bez podatku”, jeśli grasz w promocji, która go zdejmuje.</p></div></li><li><div><b>Tylko pewniejsze</b><p>Typ musi dawać co najmniej ${pct(Rules.least(tax(), r))} zysku i mieć co najmniej ${pct(r.min_chance)} szans na wygraną, a obaj zawodnicy po ${r.matches} meczów w bazie. Kurs od ${odds(r.min_odds)} do ${odds(r.max_odds)}. Na turniejach ATP, WTA i challengerach rynek waży więcej, bo zna tych zawodników lepiej, a typ czeka na kurs Pinnacle.</p></div></li><li><div><b>Stawka</b><p>Jedna ósma stawki Kelly'ego, najwyżej ${pl(r.stake[1])} jednostki na typ i ok. ${pl(r.day)} na dzień. Jednostka to 1% budżetu.</p></div></li></ol></div>`;
  }

  // ---------------------------------------------------------------- players
  async function pagePlayers() {
    if (!PLAYERS) {
      view.innerHTML = '<div class="loading">Wczytuję zawodników…</div>';
      try { PLAYERS = (await getJson('data/players.json')).players.map(([pid, name, nat, women, hard, clay, w, l, day]) => ({ pid, name, nat, women, hard, clay, w, l, day, key: norm(name) })); } catch { view.innerHTML = head('Zawodnicy') + empty('Nie udało się wczytać listy', 'Spróbuj odświeżyć stronę.'); return; }
      if (route()[0] !== 'zawodnicy') return;
    }
    view.innerHTML = head('Zawodnicy', `Rating wszystkich, którzy grali w ostatnich 12 miesiącach: ${pl(PLAYERS.length)} osób. 400 punktów przewagi to szansa ok. 10 do 1.`) +
      `<div class="card"><h3>Kto by wygrał</h3><p class="sub">Dowolna para, także poza dzisiejszą listą. To szybki szacunek z samego ratingu, bez formy i zmęczenia.</p><div class="calc">${[0, 1].map(i => `<span class="find"><input type="text" autocomplete="off" data-find="${i}" placeholder="${i ? 'Drugi zawodnik' : 'Pierwszy zawodnik'}" aria-label="${i ? 'Drugi zawodnik' : 'Pierwszy zawodnik'}" value="${esc(ui.duel[i]?.name || '')}"><span class="hits" hidden></span></span>`).join('')}${seg('dsurf', ui.surf, [[0, 'Twarda'], [2, 'Mączka']], 'Nawierzchnia')}</div><div class="answers" id="duel">${duel()}</div></div>
      <div class="tools">${seg('list', ui.list, [[0, 'Mężczyźni'], [1, 'Kobiety']], 'Lista')}<input type="search" id="pq" placeholder="Szukaj zawodnika" aria-label="Szukaj zawodnika"></div><div class="card" id="ptable">${playerTable('')}</div>`;
  }
  function duel() {
    const [a, b] = ui.duel; if (!a || !b) return '<p class="sub" style="grid-column:1/-1">Wpisz dwa nazwiska.</p>';
    if (a.pid === b.pid) return '<p class="sub" style="grid-column:1/-1">Wybierz dwie różne osoby.</p>';
    if (a.women !== b.women) return '<p class="sub" style="grid-column:1/-1">Ratingi mężczyzn i kobiet to osobne skale, więc takiej pary nie da się policzyć.</p>';
    const k = ui.surf === 2 ? 'clay' : 'hard', p = 1 / (1 + 10 ** ((b[k] - a[k]) / 400));
    return [[a, p], [b, 1 - p]].map(([x, q], i) => `<div class="${(i ? q > .5 : q >= .5) ? 'lead2' : ''}"><span>${esc(x.name)}</span><b>${pct(q)}</b><small>uczciwy kurs ${odds(1 / q)}, rating ${pl(x[k])}</small></div>`).join('');
  }
  function playerTable(q) {
    const w = norm(q).split(/\s+/).filter(Boolean), all = PLAYERS.filter(p => p.women === +ui.list), rank = new Map(all.map((p, i) => [p.pid, i + 1])), rows = (w.length ? all.filter(p => w.every(x => p.key.includes(x))) : all).slice(0, 100);
    return rows.length ? `<p class="sub">${w.length ? 'Pasujący zawodnicy.' : 'Pierwsza setka. Wyszukiwarka zna wszystkich.'}</p><div class="scroll"><table><thead><tr><th>Zawodnik</th><th>Twarda</th><th>Mączka</th><th class="wide">Bilans, 12 mies.</th><th class="wide">Ostatni mecz</th></tr></thead><tbody>${rows.map(p => `<tr><td><span class="dim num" style="display:inline-block;min-width:44px">${rank.get(p.pid)}.</span><b>${esc(p.name)}</b> <span class="nat">${esc(p.nat)}</span></td><td><b>${pl(p.hard)}</b></td><td>${pl(p.clay)}</td><td class="wide">${p.w}–${p.l}</td><td class="wide">${dmy(p.day + 'T12:00')}</td></tr>`).join('')}</tbody></table></div>` : '<div class="empty"><strong>Nikt taki nie grał w ostatnich 12 miesiącach</strong>Sprawdź pisownię albo przełącz listę.</div>';
  }

  // ---------------------------------------------------------------- history
  const tone = v => v > 0 ? 'pos' : v < 0 ? 'neg' : 'dim';
  const book = () => D.history.filter(p => !cfg.tax || p.taxed).map(p => ({ ...p, ...(cfg.tax ? { odds: p.odds_tax ?? p.odds, book: p.book_tax ?? p.book, closing: p.closing_tax ?? p.closing, gain: p.profit_tax, stake: p.units_tax, hope: p.ev_tax } : { gain: p.profit, stake: p.units, hope: p.ev }) }));
  const settled = () => book().filter(p => p.status === 'won' || p.status === 'lost').sort((a, b) => a.starts < b.starts ? -1 : 1);
  function tally(list) {
    const drop = xs => { let peak = 0, run = 0, worst = 0; for (const x of xs) { run += x; peak = Math.max(peak, run); worst = Math.max(worst, peak - run); } return worst; };
    const sum = f => list.reduce((n, p) => n + f(p), 0), n = list.length, flat = sum(p => p.gain), kelly = sum(p => p.gain * p.stake), staked = sum(p => p.stake), cl = list.filter(p => p.closing != null), roi = n ? flat / n : null, sd = n > 1 ? Math.sqrt(sum(p => (p.gain - roi) ** 2) / (n - 1)) : null;
    return { n, won: list.filter(p => p.status === 'won').length, flat, kelly, staked, roi, kroi: staked ? kelly / staked : null, drop: drop(list.map(p => p.gain)), kdrop: drop(list.map(p => p.gain * p.stake)), hope: n ? sum(p => p.hope) / n : null, half: sd == null ? null : 1.96 * sd / Math.sqrt(n), closing: cl.length ? cl.reduce((s, p) => s + p.closing, 0) / cl.length : null, up: cl.length ? cl.filter(p => p.closing > 0).length / cl.length : null, ncl: cl.length };
  }
  function curve(list) {
    const days = [...new Set(list.map(p => ymd(p.starts)))].sort(); let f = 0, k = 0;
    const pts = [{ f: 0, k: 0 }, ...days.map(d => { for (const p of list) if (ymd(p.starts) === d) { f += p.gain; k += p.gain * p.stake; } return { d, f, k }; })];
    const W = 640, H = 220, L = 44, R = 12, Y = 14, B = 26, all = pts.flatMap(p => [p.f, p.k]), raw = Math.max(1, Math.max(...all) - Math.min(...all)) / 4, mag = 10 ** Math.floor(Math.log10(raw)), st = [1, 2, 5, 10].find(m => m * mag >= raw) * mag;
    const lo = Math.floor(Math.min(...all) / st) * st, hi = Math.max(lo + st, Math.ceil(Math.max(...all) / st) * st), x = i => L + i * (W - L - R) / (pts.length - 1), y = v => Y + (hi - v) * (H - Y - B) / (hi - lo);
    let grid = ''; for (let v = lo; v <= hi + st / 2; v += st) grid += `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" class="${Math.abs(v) < st / 2 ? 'zero' : ''}"/><text x="${L - 7}" y="${y(v) + 4}" text-anchor="end">${signed(Math.abs(v) < st / 2 ? 0 : v, st < 1 ? 1 : 0)}</text>`;
    const path = c => pts.map((p, i) => (i ? 'L' : 'M') + x(i).toFixed(1) + ' ' + y(p[c]).toFixed(1)).join(''), day = d => dmy(d + 'T12:00');
    return `<div class="card"><h3>Zysk w jednostkach</h3><p class="sub">Suma po każdym dniu, te same typy przy dwóch sposobach stawkowania.</p><div class="legend"><span><i class="f"></i>Płaska 1 j.: <b>${signed(f, 2)} j.</b></span><span><i class="k"></i>Kelly: <b>${signed(k, 2)} j.</b></span></div><div class="curve"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Zysk narastająco: płaska stawka ${signed(f, 2)} j., ćwierć Kelly ${signed(k, 2)} j.">${grid}<path class="k" d="${path('k')}"/><path class="f" d="${path('f')}"/><text x="${x(1)}" y="${H - 6}" text-anchor="${days.length > 1 ? 'start' : 'end'}">${day(days[0])}</text>${days.length > 1 ? `<text x="${W - R}" y="${H - 6}" text-anchor="end">${day(days[days.length - 1])}</text>` : ''}</svg></div></div>`;
  }
  function sense(t) {
    const need = 200, lo = t.roi - t.half, hi = t.roi + t.half;
    const [cls, word, why] = !t.n ? ['', 'Jeszcze nie wiadomo', 'Pierwsze typy rozliczą się po meczach.'] : t.n < need ? ['', `Za wcześnie, ${t.n} z ${need} typów`, 'Przy tak małej liczbie wynik zależy głównie od szczęścia.'] : lo > 0 ? ['won', 'Na razie ma sens', 'Zysk jest większy, niż dałoby się łatwo wytłumaczyć szczęściem.'] : hi < 0 ? ['lost', 'Na razie nie ma sensu', 'Strata jest większa, niż dałoby się łatwo wytłumaczyć pechem.'] : ['', 'Jeszcze nie widać', 'Wynik mieści się w granicach zwykłego szczęścia i pecha.'];
    const r = (n, v, s) => `<tr><td><span class="name"><b>${n}</b><small>${s}</small></span></td><td>${v}</td></tr>`;
    return `<div class="card"><h3>Czy to ma sens</h3><p class="verdict"><span class="tag ${cls}">${word}</span> ${why}</p><table class="wrap"><tbody>${r('Zwrot przy stawce 1 j.', t.n ? `<b class="${tone(t.roi)}">${spct(t.roi)}</b>` : '–', t.hope != null ? `model spodziewał się ${spct(t.hope)}` : 'obok tego, czego spodziewał się model')}${r('Prawdopodobny zakres', t.n >= 30 ? `${spct(lo, 0)} do ${spct(hi, 0)}` : '–', t.n >= 30 ? 'im więcej typów, tym węższy' : 'od 30 typów')}${r('Kurs wobec ostatniej ceny rynku', t.closing == null ? '–' : `<b class="${tone(t.closing)}">${spct(t.closing)}</b>`, t.closing == null ? 'ile typ był wart w chwili startu' : `na plus w ${pct(t.up)} z ${pl(t.ncl)} typów`)}</tbody></table><p class="note">Ostatni wiersz mówi najszybciej: jeśli jest na plusie, rynek przyznaje modelowi rację, zanim wyniki zdążą to pokazać. Liczony bez podatku.</p></div>`;
  }
  const RESULT = { won: '<span class="tag won">trafiony</span>', lost: '<span class="tag lost">nietrafiony</span>', void: '<span class="tag">zwrot</span>', pending: '<span class="tag">czeka</span>' };
  function historyValue() {
    const all = book(), done = settled(), t = tally(done), wait = all.filter(p => p.status === 'pending'), closed = all.filter(p => p.status !== 'pending'), dash = '–';
    const line = p => { const end = p.status === 'won' || p.status === 'lost'; return `<tr><td><span class="name"><b>${esc(p['name' + p.side])}</b><small>z: ${esc(p['name' + (3 - p.side)])}, ${esc(p.event)}, ${dmy(p.starts)}${p.score ? ', ' + esc(p.score).split(' ').map(x => `<span class="set">${x}</span>`).join(' ') : ''}${p.ret ? ' krecz' : ''}</small></span></td><td>${odds(p.odds)}<small>${D.books[p.book]?.name || esc(p.book)}</small></td><td${p.status === 'pending' ? '' : ' class="wide"'}>${pl(p.stake, 1)}</td><td class="wide">${RESULT[p.status]}</td>${end ? `<td class="${tone(p.gain)}">${signed(p.gain, 2)}</td><td class="${tone(p.gain)}">${signed(p.gain * p.stake, 2)}<small class="thin">z ${pl(p.stake, 1)} j.</small></td>` : p.status === 'void' ? '<td class="dim">zwrot</td><td class="dim">zwrot</td>' : '<td class="wide"></td><td class="wide"></td>'}</tr>`; };
    const table = (xs, cls = '') => `<div class="scroll"><table class="wrap"><thead><tr><th>Typ</th><th>Kurs</th><th class="${cls ? '' : 'wide'}">Stawka</th><th class="wide">Wynik</th><th class="${cls}">1 j.</th><th class="${cls}">Kelly</th></tr></thead><tbody>${xs.map(line).join('')}</tbody></table></div>`;
    const system = (n, s, staked, profit, roi, drop) => `<tr><td><span class="name"><b>${n}</b><small>${s}</small></span></td><td class="wide">${t.n ? pl(staked, 1) + ' j.' : dash}</td><td class="${tone(profit)}">${t.n ? signed(profit, 2) + ' j.' : dash}</td><td class="${tone(roi)}">${t.n ? spct(roi) : dash}</td><td>${t.n ? (drop ? '−' : '') + pl(drop, 2) + ' j.' : dash}</td></tr>`;
    let h = `<div class="stats">${stat('Rozliczone typy', t.n, t.n ? `${t.won} trafionych (${pct(t.won / t.n)})` : 'pierwsze po meczach')}${stat('Zysk, stawka 1 j.', t.n ? signed(t.flat, 2) + ' j.' : dash, t.n ? 'zwrot ' + spct(t.roi) : 'jednostka to 1% budżetu')}${stat('Zysk, Kelly', t.n ? signed(t.kelly, 2) + ' j.' : dash, t.n ? 'zwrot ' + spct(t.kroi) : 'stawka zależna od przewagi')}${stat('Czekają na wynik', wait.length, wait.length ? 'razem ' + pl(wait.reduce((n, p) => n + p.stake, 0), 1) + ' j.' : 'teraz żaden')}</div><div style="height:16px"></div>`;
    if (t.n) h += curve(done);
    h += `<div class="grid"><div class="card"><h3>Porównanie stawek</h3><p class="sub">Te same typy, dwa sposoby. Zwrot to zysk podzielony przez postawione jednostki.</p><div class="scroll"><table class="wrap"><thead><tr><th>Sposób</th><th class="wide">Postawione</th><th>Zysk</th><th>Zwrot</th><th>Spadek</th></tr></thead><tbody>${system('Płaska', '1 j. na każdy typ', t.n, t.flat, t.roi, t.drop)}${system('Kelly', 'więcej przy większej przewadze', t.staked, t.kelly, t.kroi, t.kdrop)}</tbody></table></div><p class="note">Spadek: największa strata od najwyższego punktu. Tyle trzeba było przetrzymać.</p></div>${sense(t)}</div>`;
    if (wait.length) h += `<div class="card"><h3>Czekają na wynik</h3>${table([...wait].reverse(), 'wide')}</div>`;
    h += closed.length ? `<div class="card"><h3>Rozliczone</h3><p class="sub">Zysk w jednostkach: przy stałej stawce 1 j. i przy stawce Kelly.</p>${table(closed.slice(0, 200))}</div>` : wait.length ? '' : empty('Historia typów zaczyna się dziś', 'Każdy typ zapisze się tu sam i rozliczy po meczu.');
    return h + '<p class="note">Zapisuje się każdy typ po najlepszym kursie z chwili, gdy pierwszy raz się pojawił, także przegrany i taki, który potem zniknął z listy. Krecz i walkower to zwrot: stawka wraca, a typ nie liczy się do zysku ani skuteczności. Niektórzy bukmacherzy rozliczają krecz inaczej, zwłaszcza po rozegraniu seta.</p>';
  }
  function historyModel() {
    const r = D.record || {}, over = D.matches.filter(m => m.state === 'post').reverse();
    let h = `<div class="stats">${stat('Rozliczone mecze', pl(r.matches || 0), 'od uruchomienia')}${stat('Trafieni zwycięzcy', r.matches ? pct(r.accuracy, 1) : '–', `w testach ${pct(D.report.recent.model.accuracy, 1)}`)}</div><div style="height:16px"></div>`;
    if (r.priced) h += `<div class="card"><h3>Model, rynek i oba razem</h3><p class="sub">Średni błąd prognoz (log loss) na ${pl(r.priced.matches)} meczach z kursami. Mniej znaczy lepiej.</p><div class="scroll"><table><thead><tr><th></th><th>Model</th><th>Rynek</th><th>Razem</th></tr></thead><tbody><tr><td>Zwycięzca meczu</td><td>${pl(r.priced.model, 4)}</td><td>${pl(r.priced.market, 4)}</td><td>${pl(r.priced.fair, 4)}</td></tr></tbody></table></div></div>`;
    return h + (over.length ? `<div class="card"><h3>Ostatnie dwie doby</h3><div class="scroll"><table class="wrap"><thead><tr><th>Mecz</th><th>Prognoza</th><th class="wide">Wynik</th><th class="wide"></th></tr></thead><tbody>${over.slice(0, 200).map(m => { const f = m.model >= .5 ? 1 : 2, ok = (m.result ? 1 : 2) === f; return `<tr><td><span class="name"><b>${esc(m.name1)} – ${esc(m.name2)}</b><small>${esc(m.event)}</small></span></td><td>${esc(last(m['name' + f]))} ${pct(Math.max(m.model, 1 - m.model))}<small class="thin ${ok ? 'pos">trafiony' : 'neg">nietrafiony'}</small></td><td class="wide">${esc(m.score)}</td><td class="wide">${ok ? '<span class="tag won">trafiony</span>' : '<span class="tag lost">nietrafiony</span>'}</td></tr>`; }).join('')}</tbody></table></div></div>` : empty('Jeszcze nic się nie rozliczyło', 'Prognozy zapisują się przed każdym meczem i rozliczają po wyniku.'));
  }
  function pageHistory() {
    view.innerHTML = head('Historia', ui.hist === 'value' ? 'Czy granie typów z listy się opłaca.' : 'Jak często model trafia zwycięzców, także bez typów.') + `<div class="tools" style="margin-top:0;margin-bottom:14px">${seg('hist', ui.hist, [['value', 'Typy'], ['model', 'Trafność modelu']], 'Część historii')}${ui.hist === 'value' ? seg('tax', cfg.tax ? 1 : 0, [[1, 'z podatkiem 12%'], [0, 'bez podatku']], 'Podatek') : ''}</div>` + (ui.hist === 'value' ? `<p style="margin:0 0 14px"><a class="btn" target="_blank" rel="noopener" href="https://view.officeapps.live.com/op/view.aspx?src=${encodeURIComponent('https://xtydan.github.io/TydanTennisEdge/tennisedge-typy.xlsx')}">Otwórz w Excelu</a></p>` + historyValue() : historyModel());
  }

  // ---------------------------------------------------------------- model
  function pageModel() {
    const R = D.report, n = R.recent, tr = (name, x) => `<tr><td>${name}</td><td>${pct(x.accuracy, 1)}</td><td>${pl(x.log_loss, 4)}</td></tr>`;
    const versus = (name, x) => x ? `<h3 style="margin-top:20px">Na meczach z kursem ${name}</h3><p class="sub">${pl(x.matches)} meczów od ${n.since} r., kursy z archiwum bez marży.</p><div class="scroll" style="margin-bottom:0"><table><thead><tr><th></th><th>Trafność</th><th>Log loss</th></tr></thead><tbody>${tr('Model', x.model)}${tr(name, x.market)}${tr('<b>Model z rynkiem</b>', x.fair)}</tbody></table></div>` : '';
    const label = cfg.tax ? 'po podatku 12%' : 'bez podatku', bets = R.bets.filter(b => b.tax === label), all = bets.at(-1), rare = all?.matches && all.bets ? Math.round(all.matches / all.bets) : 0;
    let h = head('Model', `Uczony na ${pl(D.itf_known)} meczach ITF i ${pl(D.matches_known - D.itf_known)} meczach wyższych tourów od 2017 r.`);
    const steps = `<div class="card"><h3>Od wyników do szansy</h3><ol class="steps">
      <li><div><b>Cała sieć meczów naraz</b><p>Rating każdego zawodnika jest dopasowany wspólnie z ratingami wszystkich jego rywali. Liczy się nie tylko kto wygrał, ale też gemy i punkty. Nowsze mecze ważą więcej.</p></div></li>
      <li><div><b>Kilka pamięci</b><p>Osobne ratingi z krótką i długą pamięcią, osobno mączka i twarda. Uczony model wybiera, któremu kiedy ufać.</p></div></li>
      <li><div><b>Forma i zmęczenie</b><p>Wyniki powyżej i poniżej oczekiwań, przerwy, liczba gemów z ostatnich dni, krecze, doświadczenie.</p></div></li>
      <li><div><b>Nowi zawodnicy</b><p>Zaczynają od wartości typowej dla takich debiutów: poziom turnieju, kwalifikacje, dzika karta, kraj.</p></div></li>
      <li><div><b>Sety i gemy</b><p>Mecz rozgrywany punkt po punkcie tak, żeby zgadzał się z szansą na zwycięstwo i z tym, jak mocno liczy się tu serwis.</p></div></li></ol></div>`;
    const test = `<div class="card"><h3>Test na prawdziwych meczach</h3><p class="sub">Każdy rok prognozuje model, który widział tylko wcześniejsze lata. Log loss: mniej znaczy lepiej.</p><div class="scroll" style="margin-bottom:0"><table><thead><tr><th>${n.since}–${R.years.at(-1).year}</th><th>Trafność</th><th>Log loss</th></tr></thead><tbody>${tr('<b>Model</b>', n.model)}${tr('Elo (prosty ranking)', n.elo)}</tbody></table></div>${versus('Pinnacle', n.pinnacle)}${versus('Marathonbet', n.marathon)}</div>`;
    const honest = `<div class="card"><h3>Czy 70% znaczy 70%</h3><p class="sub">Pasek: jak często faworyt wygrał. Kreska: ile dawał mu model.</p>${R.calibration.map(c => `<div class="cal"><span>${c.range.replace('-', '–')}</span><span class="track"><i style="width:${c.actual * 100}%"></i><u style="left:calc(${c.predicted * 100}% - 1px)"></u></span><span>${pct(c.actual, 1)} z ${pl(c.matches)}</span></div>`).join('')}</div>`;
    const years = `<div class="card"><h3>Rok po roku</h3><div class="scroll"><table><thead><tr><th>Rok</th><th>Mecze</th><th>Trafność</th><th>Log loss</th></tr></thead><tbody>${R.years.map(y => `<tr><td>${y.year}</td><td>${pl(y.matches)}</td><td>${pct(y.accuracy, 1)}</td><td>${pl(y.log_loss, 4)}</td></tr>`).join('')}</tbody></table></div></div>`;
    const s = R.sets, sets = `<div class="card"><h3>Sety i gemy</h3><p class="sub">Prognoza obok tego, co się wydarzyło, ${pl(s.matches)} meczów.</p><div class="scroll"><table><thead><tr><th></th><th>Prognoza</th><th>Naprawdę</th></tr></thead><tbody><tr><td>Mecze zakończone 2:0</td><td>${pct(s.straight.predicted, 1)}</td><td>${pct(s.straight.actual, 1)}</td></tr><tr><td>Średnia liczba gemów</td><td>${pl(s.games.predicted, 1)}</td><td>${pl(s.games.actual, 1)}</td></tr>${s.over.map(o => `<tr><td>Powyżej ${o.line} gemu</td><td>${pct(o.predicted, 1)}</td><td>${pct(o.actual, 1)}</td></tr>`).join('')}</tbody></table></div></div>`;
    h += `<div class="grid"><div class="stack">${steps}${honest}${years}</div><div class="stack">${test}${sets}</div></div>`;
    h += `<div class="card"><div class="meta"><h3>Zasady typów na dawnych kursach</h3><span class="right">${seg('tax', cfg.tax ? 1 : 0, [[1, 'z podatkiem 12%'], [0, 'bez podatku']], 'Podatek')}</span></div><p class="sub">Kurs jak u polskiego bukmachera: opinia Pinnacle i Marathonbet z marżą 10%. Stawka 1 j. na każdy typ. ${rare ? `Typ trafia się raz na ok. ${pl(rare)} meczów z kursem.` : ''}</p><div class="scroll"><table><thead><tr><th>Rok</th><th>Typy</th><th>Trafione</th><th class="wide">Średni kurs</th><th class="wide">Oczekiwany zwrot</th><th>Zwrot</th></tr></thead><tbody>${bets.map(b => `<tr><td>${b.year === 'razem' ? '<b>Razem</b>' : b.year}</td><td>${pl(b.bets)}</td><td>${pct(b.won)}</td><td class="wide">${odds(b.odds)}</td><td class="wide">${spct(b.expected)}</td><td class="${tone(b.roi)}">${spct(b.roi)} <span class="dim">±${pl(b.half * 100, 0)}</span></td></tr>`).join('')}</tbody></table></div><p class="note warn">To górna granica, nie obietnica, bo nie wiadomo, o której godzinie były te kursy. Na 958 meczach z grudnia 2026 r. z dokładną historią cen rynek w 85% przypadków poszedł potem w stronę typu. Liczone po cenie zamknięcia typy bez podatku były warte ok. 6% więcej, niż kosztowały, a po podatku ok. 3% mniej. Przewaga jest więc wcześnie i bez podatku. Bukmacherzy mają też niskie limity na ITF i ograniczają konta, które wygrywają. Prawdziwym sprawdzianem jest Historia.</p></div>`;
    h += `<div class="card"><h3>Źródła danych</h3><p class="sub">Stan z ostatniego odświeżenia, ${ago(D.generated_at)}. Model wyuczony ${dmy(D.trained_at)}.</p><div class="srcs">${D.sources.map(x => `<div class="src${x.ok ? '' : ' bad'}"><i></i><div><b>${esc(x.name)}</b> <span>${esc(x.note)}</span></div></div>`).join('')}</div></div>`;
    view.innerHTML = h;
  }

  // ---------------------------------------------------------------- frame
  // 401: logged out in the meantime; the server answers the page itself with the login form and then leads back here
  async function getJson(url) { const r = await fetch(url, { cache: 'no-cache' }); if (r.status === 401) location.reload(); if (!r.ok) throw new Error(r.status); return r.json(); }
  const route = () => decodeURIComponent(location.hash.replace(/^#\/?/, '')).split('/').filter(Boolean).concat('').slice(0, 3);
  function status() {
    const old = (Date.now() - new Date(D.generated_at)) / 60000 > 100, el = $('#fresh'); el.className = 'fresh ' + (old ? 'old' : 'ok'); el.title = 'Ostatnie odświeżenie kursów i prognoz'; $('span', el).textContent = (innerWidth < 860 ? '' : 'Kursy: ') + ago(D.generated_at);
    const n = livePicks().length, c = $('#pickCount'); c.hidden = !n; c.textContent = n;
  }
  const TITLES = { typy: 'Typy', zawodnicy: 'Zawodnicy', historia: 'Historia', model: 'Model' };
  function render(top = true) {
    const [r, a] = route(), page = { mecz: () => pageMatch(a), typy: pagePicks, zawodnicy: pagePlayers, historia: pageHistory, model: pageModel }[r] || pageMatches, tab = TITLES[r] ? r : 'mecze';
    document.querySelectorAll('.tabs a').forEach(x => { x.classList.toggle('on', x.dataset.tab === tab); x.dataset.tab === tab ? x.setAttribute('aria-current', 'page') : x.removeAttribute('aria-current'); });
    document.title = (TITLES[r] ? TITLES[r] + ' · ' : '') + 'TENNISEDGE';
    if (top) scrollTo(0, 0);
    page(); status();
  }
  function again() { const y = scrollY; render(false); scrollTo(0, y); }
  const parse = v => { const x = parseFloat(String(v).replace(',', '.').replace('−', '-').replace('+', '')); return isFinite(x) ? Math.round(x * 2) / 2 : 0; };
  function setLine(box, change) {
    const id = box.dataset.calc, c = ui.calc[id], d = detail.get(id), i = $('input', box); if (!c || !d) return;
    if (change.kind) { c.kind = change.kind; } else c.line[c.kind] = change.step ? parse(i.value) + change.step : parse(i.value);
    if (c.kind === 'total') c.line.total = Math.max(0, c.line.total);
    i.value = String(c.line[c.kind]); $('[data-answers]', box.parentElement).innerHTML = answers(d, d, c);
  }
  view.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    const s = b.dataset, focus = q => $(q)?.focus({ preventScroll: true });
    if (s.step) setLine(b.closest('[data-calc]'), { step: +s.step });
    else if (s.sex != null) { ui.sex = s.sex; again(); focus(`[data-sex="${s.sex}"]`); }
    else if (s.tax != null) { cfg.tax = s.tax === '1'; keepCfg(); again(); focus(`[data-tax="${s.tax}"]`); }
    else if (s.hist) { ui.hist = s.hist; again(); focus(`[data-hist="${s.hist}"]`); }
    else if (s.list != null) { ui.list = +s.list; again(); focus(`[data-list="${s.list}"]`); }
    else if (s.dsurf != null) { ui.surf = +s.dsurf; again(); focus(`[data-dsurf="${s.dsurf}"]`); }
    else if (s.take) { const [i, pid] = s.take.split(':').map(Number); ui.duel[i] = PLAYERS.find(p => p.pid === pid); $(`[data-find="${i}"]`).value = ui.duel[i].name; b.parentElement.hidden = true; $('#duel').innerHTML = duel(); }
  });
  view.addEventListener('change', e => {
    const t = e.target;
    if (t.id === 'net') { cfg.net = t.checked; keepCfg(); listMatches(); }
    else if (t.id === 'priced' || t.id === 'value') { ui[t.id] = t.checked; listMatches(); }
    else if (t.dataset.book) { const on = new Set(mine()); t.checked ? on.add(t.dataset.book) : on.delete(t.dataset.book); cfg.books = on.size ? [...on] : null; keepCfg(); again(); }
    else if (t.closest('[data-calc]')) setLine(t.closest('[data-calc]'), t.dataset.k === 'kind' ? { kind: t.value } : {});
  });
  view.addEventListener('input', e => {
    const t = e.target;
    if (t.id === 'q') { ui.q = t.value; listMatches(); }
    else if (t.id === 'pq') $('#ptable').innerHTML = playerTable(t.value);
    else if (t.dataset.find) {
      const i = +t.dataset.find, w = norm(t.value).split(/\s+/).filter(Boolean), box = t.nextElementSibling, hits = w.length && w.join('').length > 1 ? PLAYERS.filter(p => w.every(x => p.key.includes(x))).slice(0, 7) : [];
      ui.duel[i] = null; $('#duel').innerHTML = duel(); box.hidden = !hits.length; box.innerHTML = hits.map(p => `<button type="button" data-take="${i}:${p.pid}"><span>${esc(p.name)}</span><small>${esc(p.nat)}, ${p.women ? 'K' : 'M'}, ${pl(p.hard)}</small></button>`).join('');
    }
  });
  document.addEventListener('click', e => { if (!e.target.closest('.find')) document.querySelectorAll('.hits').forEach(x => { x.hidden = true; }); });
  // do not redraw under the user's fingers
  async function refresh() { try { const d = await getJson('data/index.json'); if (d.generated_at === D.generated_at) return; D = d; PLAYERS = null; detail.clear(); const el = document.activeElement; if (el && view.contains(el) && /INPUT|SELECT/.test(el.tagName)) status(); else again(); } catch { /* keep what is on the page */ } }
  addEventListener('hashchange', () => render());
  document.addEventListener('visibilitychange', () => { if (!document.hidden && D) refresh(); });
  // the page is on cs2edge.net and opens with an account of CS2EDGE: the same account menu as there
  const acct = $('#acct'), abtn = $('.abtn', acct), menu = $('.amenu', acct), me = (path, method) => fetch(path, { method, headers: { 'X-CS2EDGE': '1' } });
  const unfold = on => { menu.hidden = !on; abtn.setAttribute('aria-expanded', on); };
  me('/api/me', 'GET').then(r => r.ok ? r.json() : null).then(u => {
    if (!u || !u.username) { acct.hidden = true; return; }
    const admin = u.effective_role === 'admin', names = { '/all-picks': 'Wszystkie typy' };
    const links = [...(admin ? [['/admin', 'Panel admina']] : []), ...(u.admin_links || []).filter(l => l.url !== '/tennis/').map(l => [l.url, names[l.url] || l.name])];
    links.splice(admin ? 2 : 0, 0, ['/', 'CS2EDGE']);           // other sites together; the server names them only to the admin
    menu.innerHTML = `<div class="ahead"><b>${esc(u.username)}</b>${admin ? '<span>Admin</span>' : ''}</div>${links.map(([url, name]) => `<a href="${esc(url)}">${esc(name)}</a>`).join('')}<a href="/login?next=tennis&change=1">Zmień hasło</a><button type="button" id="logout">Wyloguj</button><p><a href="/terms">Regulamin</a> · <a href="/privacy">Prywatność</a>${u.role === 'admin' ? '' : ' · <a href="/login?next=tennis&delete=1">Usuń konto</a>'}</p>`;
    $('#logout').addEventListener('click', () => me('/api/logout', 'POST').finally(() => { location.href = '/login?next=tennis'; }));
    abtn.addEventListener('click', () => unfold(menu.hidden));
    document.addEventListener('click', e => { if (!acct.contains(e.target)) unfold(false); });
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && !menu.hidden) { unfold(false); abtn.focus(); } });
  }).catch(() => { acct.hidden = true; });
  getJson('data/index.json').then(d => { D = d; render(); setInterval(refresh, 300000); setInterval(status, 60000); }).catch(() => { view.innerHTML = empty('Nie udało się wczytać prognoz', 'Odśwież stronę za chwilę. Jeśli to się powtarza, trwa publikowanie nowej wersji.'); });
})();
