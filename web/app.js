/* TENNISEDGE page. Data: data/index.json (matches, picks, history, report), data/match-<id>.json (one match), data/players.json.
   Chances and prices come from the server run every half an hour; the browser only applies the chosen bookmakers and the tax. */
(() => {
  'use strict';
  const $ = (s, el = document) => el.querySelector(s), view = $('#view');
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const SURF = ['hard', 'indoor hard', 'clay', 'grass', 'carpet'];
  const ISO = Object.fromEntries('ALB:AL ALG:DZ AND:AD ANG:AO ANT:AG ARG:AR ARM:AM ARU:AW AUS:AU AUT:AT AZE:AZ BAH:BS BAN:BD BAR:BB BDI:BI BEL:BE BEN:BJ BER:BM BIH:BA BLR:BY BOL:BO BOT:BW BRA:BR BRN:BH BUL:BG BUR:BF CAM:KH CAN:CA CGO:CG CHI:CL CHN:CN CIV:CI CMR:CM COD:CD COL:CO CRC:CR CRO:HR CUB:CU CUR:CW CYP:CY CZE:CZ DEN:DK DOM:DO ECU:EC EGY:EG ESA:SV ESP:ES EST:EE ETH:ET FIN:FI FRA:FR GAB:GA GBR:GB GEO:GE GER:DE GHA:GH GRE:GR GUA:GT GUD:GP GUM:GU HAI:HT HKG:HK HON:HN HUN:HU INA:ID IND:IN IRI:IR IRL:IE IRQ:IQ ISL:IS ISR:IL ITA:IT JAM:JM JOR:JO JPN:JP KAZ:KZ KEN:KE KGZ:KG KOR:KR KOS:XK KSA:SA KUW:KW LAO:LA LAT:LV LBA:LY LBN:LB LIE:LI LTU:LT LUX:LU MAD:MG MAR:MA MAS:MY MDA:MD MDV:MV MEX:MX MGL:MN MKD:MK MLT:MT MNE:ME MON:MC MOZ:MZ MRI:MU MYA:MM NAM:NA NCA:NI NED:NL NEP:NP NGR:NG NOR:NO NZL:NZ OMA:OM PAK:PK PAN:PA PAR:PY PER:PE PHI:PH POL:PL POR:PT PUR:PR QAT:QA REU:RE ROU:RO RSA:ZA RUS:RU RWA:RW SEN:SN SGP:SG SIN:SG SLO:SI SMR:SM SRB:RS SRI:LK SUD:SD SUI:CH SVK:SK SWE:SE SYR:SY TAN:TZ THA:TH TOG:TG TPE:TW TTO:TT TRI:TT TUN:TN TUR:TR UAE:AE UGA:UG UKR:UA URU:UY USA:US UZB:UZ VEN:VE VIE:VN ZAM:ZM ZIM:ZW'.split(' ').map(x => x.split(':')));
  const REGION = (() => { try { return new Intl.DisplayNames(['en'], { type: 'region' }); } catch { return null; } })();
  const country = c => { try { return ISO[c] && REGION ? REGION.of(ISO[c]) : c || ''; } catch { return c; } };
  let D = null, PLAYERS = null;
  const detail = new Map(), ui = { sex: '', priced: false, value: false, q: '', hist: 'value', h: { span: 'all', from: '', to: '', kind: '', book: '', q: '', result: '', sort: 'new' }, calc: {}, list: 0, duel: [null, null], surf: 0 };
  const cfg = { tax: true, books: null };
  try { Object.assign(cfg, JSON.parse(localStorage.getItem('tennisedge') || '{}')); } catch { /* private window */ }
  const keepCfg = () => { try { localStorage.setItem('tennisedge', JSON.stringify(cfg)); } catch { /* private window */ } };

  // ---------------------------------------------------------------- numbers and words
  const num = (v, d = 0) => v == null || !isFinite(v) ? '–' : v.toLocaleString('en-GB', { minimumFractionDigits: d, maximumFractionDigits: d });
  const pct = (v, d = 0) => v == null || !isFinite(v) ? '–' : num(v * 100, d) + '%';
  const sign = (v, s) => (v > 0 ? '+' : v < 0 ? '−' : '') + s;
  const spct = (v, d = 1) => v == null || !isFinite(v) ? '–' : sign(Math.round(v * 1000) / 1000, pct(Math.abs(v), d));
  const signed = (v, d = 1) => v == null ? '–' : sign(+v.toFixed(d), num(Math.abs(v), d));
  const odds = v => v == null || !isFinite(v) ? '–' : v >= 20 ? v.toFixed(0) : v.toFixed(2);
  const plural = (n, a, b) => n === 1 ? a : b;
  const time = t => new Date(t).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
  const dmy = t => new Date(t).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
  const ymd = t => { const d = new Date(t); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
  const dayOf = m => m.starts ? ymd(m.starts) : m.day;
  const ago = t => { const m = Math.max(0, Math.round((Date.now() - new Date(t)) / 60000)); return m < 1 ? 'just now' : m < 60 ? m + ' min ago' : m < 2880 ? Math.round(m / 60) + ' h ago' : Math.round(m / 1440) + ' days ago'; };
  function dayName(d) {
    const x = new Date(d + 'T12:00:00'), full = x.toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' }), n = Math.round((x - new Date(ymd(Date.now()) + 'T12:00:00')) / 864e5);
    const near = { '-1': 'Yesterday', 0: 'Today', 1: 'Tomorrow' }[n]; return near ? [near, full] : [full, ''];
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
    return { k1: 1 / p, k2: 1 / (1 - p), rough: !one, from: one ? D.books[one.book].name : 'average of the Polish ones' };
  }
  const netOdds = (n, side) => n ? (n.rough ? '~' : '') + odds(n['k' + side]) : '–';

  // ---------------------------------------------------------------- explanations
  /* What the words on the page mean. Shown over a word with a dotted line (mouse, keyboard) or after a tap on it. */
  const TIPS = {
    // chances and prices
    model: 'The chance from the model alone, before it looks at any odds.',
    market: 'The chance from bookmaker odds with their margin removed. Pinnacle counts the most, because its odds are the most accurate.',
    pinnacle: 'Odds at Pinnacle, the bookmaker with the lowest margin. Only for comparison.',
    fair: 'Fair chance: the model and the market joined into one number. In tests it was more accurate than either of them alone.',
    odds: 'The best odds among the bookmakers you chose. Green = value. A dash: nobody has odds for this match yet.',
    netOdds: 'The odds a bookmaker without a margin would give: from Pinnacle, or Unibet, or the average of the Polish ones (then with a ~, because it is rough).',
    ev: 'Expected value: the average profit as a share of the stake if the fair chance is exact. A single bet still often loses.',
    evList: 'Expected value of the pick, if there is one. Empty = no pick in this match.',
    price: 'The best odds among the bookmakers you chose.',
    stake: 'How many units to bet: an eighth of the Kelly stake, so more when the edge is bigger. One unit (u) is 1% of your bankroll.',
    limit: 'The lowest odds at which this pick still has the value it needs. Below them it is better to skip it.',
    fairOdds: 'The odds at which the bet breaks even. Higher odds at a bookmaker mean an edge for you.',
    margin: 'The part the bookmaker keeps for himself. The lower it is, the better the odds for you.',
    compareOnly: 'You cannot bet here from Poland. The odds are shown only for comparison.',
    tax: 'Polish bookmakers take 12% off every stake, so odds of 2.00 work like 1.76. Choose “no tax” if you play where it is not taken.',
    books: 'Picks and the best odds are taken only from the bookmakers ticked here.',
    priced: 'Hides matches for which nobody has odds yet.', net: 'Shows the odds without the margin of the bookmaker instead of the real ones.', onlyValue: 'Shows only the matches with a pick.',
    // a match
    seed: 'Seeding in the tournament. The lower the number, the higher the ranking.', time: 'Start of the match in your local time. A dash: the hour is not known yet.',
    live: 'The match is on, or it is over and the result has not come in yet. The forecast no longer changes.', done: 'The match is over. The forecast shown is the last one made before it started.',
    void_: 'The match was not played, for example because of a withdrawal.', ret: 'One of the players retired during the match.',
    hit: 'The model named the winner.', miss: 'The model named the other player.',
    straight: 'The chance to win the match in two sets.', three: 'The chance to win the match in three sets.', first: 'The chance to win the first set.',
    calc: 'Enter a line and the model gives the chance of both sides, so you can check the odds of any bookmaker. It is a calculator, not a pick: on games the market was more accurate than the model.',
    why: 'The longer the bar, the more this factor moves the chance towards the player on that side.',
    ratingHard: 'Strength on hard courts from all results, weighted by how recent they are and who the opponents were. 400 points more means about 10 to 1.',
    ratingClay: 'Strength on clay from all results, weighted by how recent they are and who the opponents were. 400 points more means about 10 to 1.',
    year: 'Matches won and lost in the last 12 months.', surface: 'Matches won and lost on this surface in the last 12 months.',
    serve: 'The share of points won on his or her own serve in the last 12 months.', ret_: 'The share of points won when the opponent serves, in the last 12 months.',
    rest: 'A long break often means a weaker start, no break at all means tired legs. The model takes both into account.', week: 'How many games he or she played in the last 7 days. Many games mean fatigue.',
    meetings: 'Earlier matches of these two players against each other.', lastGames: 'The latest matches in the database, newest first. The coloured mark shows the surface.',
    // history
    span: 'Which days are shown and counted. All numbers below change with it. The day of a match is the day it started in your local time.',
    settled: 'Picks from matches that are already over.', waiting: 'Picks that are saved, but their match is not over yet.',
    flat: 'Profit if every pick had the same stake: 1 unit.', kelly: 'Profit with Kelly stakes: more on the picks with a bigger edge.',
    system: 'The same picks, counted with two ways of staking.', sFlat: 'The same 1 unit on every pick, whatever the edge.', sKelly: 'A part of the stake given by the Kelly formula: the bigger the edge and the lower the odds, the higher the stake. Since 2 January 2027 it is an eighth, before that a quarter.',
    staked: 'All stakes added up, in units.', profit: 'Won minus lost, in units (u). One unit is 1% of the bankroll.',
    roi: 'Profit divided by the units staked. +5% means 5 of profit on every 100 bet.', drop: 'Drawdown: the biggest loss from the highest point. It shows how bad a losing run you had to sit through.',
    range: 'With this many picks, the true ROI most likely (95%) lies in this range. As long as it includes zero, the result may be just good or bad luck.',
    clv: 'How much better the odds of the pick were than the fair odds of the market just before the start. A plus means the market moved towards the pick.',
    verdict: 'It looks at the ROI together with its likely range. Below 200 picks it gives no verdict, because luck decides too much.',
    chart: 'The running total of profit, day after day.',
    pick: 'The player the bet is on, the opponent, the tournament and the result.', pickOdds: 'The best odds at the moment the pick first appeared, and the bookmaker.', result: 'Won, lost, or a refund after a retirement or a walkover.',
    tWon: 'The bet won.', tLost: 'The bet lost.', tVoid: 'A retirement or a walkover: the stake comes back and the pick does not count in the results.', tPending: 'The match is not over yet.',
    graded: 'Matches forecast before the start that are already over.', forecast: 'The player named by the model and the chance.', final: 'Result in sets, the first player first.', named: 'Did the player named by the model win?',
    blend: 'The same matches judged by the model alone, by the market alone and by both together. It shows if joining them helps.',
    // the model and the players
    accuracy: 'How often the player named as the favourite won.',
    logloss: 'The error of the chances, lower is better. It punishes confident forecasts that turn out wrong. A coin flip gives 0.693.',
    who: 'Who made the forecast that is compared here.', elo: 'A simple ranking: points for wins, more for beating strong players. A good model has to beat it.', both: 'The model and the odds joined, the way picks are made.',
    honest: 'If the model gives 70%, such players should win about 70% of the time. Then its chances can be compared with odds.',
    testYear: 'Every year was forecast by a model that had only seen earlier years.', testMatches: 'How many matches were forecast in the test.',
    setsPredicted: 'What the model expected on average.', setsActual: 'What really happened in these matches.',
    testPicks: 'How many picks the present rules would have made.', testWon: 'How many of them would have won.', testOdds: 'Average odds of these picks.', testExpected: 'The ROI the model expected from them.', testRoi: 'The ROI they would have brought with 1 unit on each. After ± is the margin of luck (95%).',
    upcoming: 'Matches the model already has a forecast for.', value: 'Matches in which the odds are clearly better than the fair chance and all the rules of a pick are met.', picksRoi: 'ROI of the settled picks with a fixed stake of 1 unit.',
    player: 'Everyone who has played in the last 12 months, from the strongest by the rating on hard courts.', hard: 'Rating on hard courts. 400 points more means about 10 to 1.', clay: 'Rating on clay. 400 points more means about 10 to 1.', lastMatch: 'The day of the last match in the database.',
    duel: 'A quick estimate from the ratings alone. The forecast of a real match also uses form, fatigue and odds.',
    fresh: 'The last refresh of odds and forecasts. It happens about every half an hour, day and night.',
    draws: 'Results and draws of the ITF, ATP and WTA tournaments. The ratings are made from this.', bookSource: 'Odds read from this bookmaker at the last refresh.',
  };
  /* what moves a forecast, in the order of REASONS in tennisedge/build.py */
  const WHY = [
    ['Strength (all results)', 'Ratings from the whole web of results: who beat whom, by how many games and points. Newer matches count more.'],
    ['Odds from earlier matches', 'What bookmakers thought of both players in their earlier matches.'],
    ['Form', 'Results above or below what was expected in the last weeks, winning runs and the time since the last defeat.'],
    ['Experience and level', 'How many matches they have played, how long they have been on tour and at what level.'],
    ['Rhythm and fatigue', 'Breaks, the number of games played in the last days, retirements, travel and a change of surface.'],
    ['Match conditions', 'Everything else: the surface, the level and the round of the tournament, seeding, playing at home.'],
  ];
  const tipOf = t => ` data-tip="${esc(TIPS[t] || t)}"`;
  // a word with an explanation; inside a link it must not take the keyboard focus
  const word = (label, t, focus = true) => `<span class="q"${focus ? ' tabindex="0"' : ''}${tipOf(t)}>${label}</span>`;
  const th = (label, t = '', cls = '') => `<th${cls ? ` class="${cls}"` : ''}${t ? tipOf(t) : ''}>${t ? `<span class="q" tabindex="0">${label}</span>` : label}</th>`;
  const named = ok => ok ? `<span class="tag won"${tipOf('hit')}>correct</span>` : `<span class="tag lost"${tipOf('miss')}>wrong</span>`;
  /* the odds of the other bookmakers next to the best ones */
  function oddsTip(m, side) {
    const v = m.odds.filter(x => mine().includes(x.book)).sort((a, b) => b['k' + side] - a['k' + side]); if (!v.length) return '';
    const p = m.fair == null ? null : side === 1 ? m.fair : 1 - m.fair;
    return v.map(x => `${D.books[x.book].name} ${odds(x['k' + side])}`).join(', ') + '.' + (p ? ` Fair odds: ${odds(1 / p)}.` : '');
  }
  const evTip = (p, k, e, taxed) => `Fair chance ${pct(p, 1)} × odds ${odds(k)}${taxed ? ' × 0.88 after tax' : ''} − 1 = ${spct(e)}. ${e <= 0 ? 'The odds are too low for this chance.' : e < Rules.least(taxed ? 1 : 0, D.rules) ? `It pays, but a pick needs at least ${pct(Rules.least(taxed ? 1 : 0, D.rules))}.` : p < D.rules.min_chance ? `A pick also needs a chance of at least ${pct(D.rules.min_chance)}.` : 'Enough for a pick, if the other rules are met.'}`;

  // ---------------------------------------------------------------- small pieces
  const court = s => `<span class="court s${s}" data-tip="Surface: ${SURF[s]}"><svg viewBox="0 0 17 26" aria-hidden="true"><path d="M2.500 2.500h12v21h-12zM2.500 13h12M4.700 2.500v21M12.300 2.500v21M4.700 8h7.600M4.700 18h7.600M8.500 8v10"/></svg></span>`;
  const chip = (v, val, title = '') => v == null ? '<span class="odds none">–</span>' : `<span class="odds${val ? ' val' : ''}"${title ? tipOf(title) : ''}>${odds(v)}</span>`;
  const head = (title, lead = '') => `<div class="top"><h1>${title}<em>.</em></h1>${lead ? `<p class="lead">${lead}</p>` : ''}</div>`;
  const stat = (label, value, small, t = '') => `<div class="stat"><span>${t ? word(label, t) : label}</span><strong>${value}</strong><small>${small}</small></div>`;
  const empty = (a, b) => `<div class="card empty"><strong>${a}</strong>${b}</div>`;
  const seg = (name, value, items, label) => `<div class="seg" role="group" aria-label="${label}">${items.map(([k, n]) => `<button data-${name}="${k}" class="${String(value) === String(k) ? 'on' : ''}" aria-pressed="${String(value) === String(k)}">${n}</button>`).join('')}</div>`;
  const place = m => [m.women ? 'women' : 'men', SURF[m.surf], country(m.nation)].filter(Boolean).join(', ');

  // ---------------------------------------------------------------- list of matches
  function row(m, value) {
    const fav = m.model >= .5 ? 1 : 2, p = s => s === 1 ? m.model : 1 - m.model, q = s => m.market == null ? null : s === 1 ? m.market : 1 - m.market;
    const clean = cfg.net ? net(m) : null, over = m.state === 'post' || m.state === 'void', won = m.result == null ? 0 : m.result ? 1 : 2;
    const who = s => `<span class="${over ? (won === s ? 'won' : '') : fav === s ? 'fav' : ''}"><b>${esc(m['name' + s])}</b><i>${esc(m['nat' + s] || '')}</i>${m['seed' + s] ? `<em${tipOf('seed')}>${m['seed' + s]}</em>` : ''}</span>`;
    const when = `<span class="when"><b>${m.starts ? time(m.starts) : '–'}</b><small>${m.state === 'in' ? `<span${tipOf('live')}>in play</span>` : esc(m.round || '')}</small></span>`;
    const chance = `<span>${[1, 2].map(s => `<span class="pc${fav === s ? ' fav' : ''}">${pct(p(s))}</span>`).join('')}</span>`;
    const body = over ? `${when}<span class="who2">${who(1)}${who(2)}</span>${chance}<span class="res"><span class="sc">${m.state === 'void' ? `<span${tipOf('void_')}>not played</span>` : esc(m.score) + (m.ret ? ` <span${tipOf('ret')}>ret.</span>` : '')}</span><span>${m.state === 'void' ? '' : named(won === fav)}</span></span>`
      : `${when}<span class="who2">${who(1)}${who(2)}</span>${chance}
        <span class="wide">${[1, 2].map(s => `<span class="ref">${pct(q(s))}</span>`).join('')}</span><span class="wide">${[1, 2].map(s => `<span class="ref">${odds(m['sharp' + s])}</span>`).join('')}</span>
        <span>${[1, 2].map(s => cfg.net ? `<span class="odds net${m.state === 'pre' && clean ? '' : ' none'}">${m.state === 'pre' ? netOdds(clean, s) : '–'}</span>` : chip(m.state === 'pre' ? best(m, s) : null, value && value.side === s, m.state === 'pre' ? oddsTip(m, s) : '')).join('')}</span><span class="wide">${[1, 2].map(s => `<span class="val"${value && value.side === s ? tipOf(evTip(value.fair, value.odds, value.ev, cfg.tax)) : ''}>${value && value.side === s ? spct(value.ev, 0) : ''}</span>`).join('')}</span>`;
    return m.detail ? `<a class="m${over ? ' over' : ''}" href="#/match/${m.mid}">${body}</a>` : `<div class="m${over ? ' over' : ''}">${body}</div>`;
  }
  const norm = s => String(s).normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/ł/g, 'l').toLowerCase();

  function pageMatches() {
    const picks = new Map(livePicks().map(p => [p.mid, p])), next = D.matches.filter(m => m.state === 'pre'), priced = next.filter(m => m.odds.length), r = D.report.recent, h = tally(settled());
    let out = head('Tennis matches', 'The chance of every player worked out from the whole web of results, next to bookmaker odds.');
    out += `<div class="stats">${stat('Upcoming matches', next.length, `${priced.length} with odds`, 'upcoming')}${stat('Value picks', picks.size, cfg.tax ? 'after 12% tax' : 'no tax', 'value')}${stat('Winners named', pct(r.model.accuracy, 1), `test on ${num(r.model.matches)} matches`, 'accuracy')}${h.n ? stat('ROI of picks', spct(h.roi), `${h.n} ${plural(h.n, 'pick', 'picks')}, 1u each`, 'picksRoi') : stat('ROI of picks', '–', 'first results after the matches', 'picksRoi')}</div>`;
    out += `<div class="tools">${seg('sex', ui.sex, [['', 'All'], ['0', 'Men'], ['1', 'Women']], 'Men or women')}<label class="check"${tipOf('priced')}><input type="checkbox" id="priced"${ui.priced ? ' checked' : ''}>With odds</label><label class="check"${tipOf('net')}><input type="checkbox" id="net"${cfg.net ? ' checked' : ''}>Odds without margin</label><label class="check"${tipOf('onlyValue')}><input type="checkbox" id="value"${ui.value ? ' checked' : ''}>Only value</label><input type="search" id="q" placeholder="Player or tournament" aria-label="Find a player or a tournament" value="${esc(ui.q)}"></div>`;
    view.innerHTML = out + '<div id="list"></div>'; listMatches(picks);
  }
  function listMatches(picks = new Map(livePicks().map(p => [p.mid, p]))) {
    const fit = m => (ui.sex === '' || String(m.women) === ui.sex) && (!ui.q || norm(m.name1 + ' ' + m.name2 + ' ' + m.event + ' ' + country(m.nation)).includes(norm(ui.q))) && (!ui.priced || m.odds.length) && (!ui.value || picks.has(m.mid));
    const all = D.matches.filter(fit), block = (list, over) => {
      const events = new Map(); list.forEach(m => { const k = m.event + '|' + m.women; if (!events.has(k)) events.set(k, []); events.get(k).push(m); });
      return `<div class="cols"><span></span><span></span><span>${word('Model', 'model')}</span>${over ? '<span></span>' : `<span class="wide">${word('Market', 'market')}</span><span class="wide">${word('Pinnacle', 'pinnacle')}</span><span>${cfg.net ? word('No margin', 'netOdds') : word('Odds', 'odds')}</span><span class="wide">${word('EV', 'evList')}</span>`}</div>`.replace('class="cols"', over ? 'class="cols m over" style="padding-top:0;padding-bottom:0"' : 'class="cols"') +
        [...events.values()].map(ms => `<section class="event"><header class="ehead">${court(ms[0].surf)}<div><h3>${esc(ms[0].event)}</h3><p>${esc(place(ms[0]))}</p></div></header>${ms.map(m => row(m, picks.get(m.mid))).join('')}</section>`).join('');
    };
    const active = all.filter(m => m.state === 'pre' || m.state === 'in'), over = all.filter(m => m.state === 'post' || m.state === 'void').reverse(), days = [...new Set(active.map(dayOf))].sort();
    let h = '';
    for (const d of days) { const [a, b] = dayName(d); h += `<div class="day"><h2>${a}</h2><span>${b}</span></div>` + block(active.filter(m => dayOf(m) === d), false); }
    if (!active.length) h += '<div style="margin-top:16px">' + (D.matches.length && (ui.q || ui.value || ui.priced || ui.sex) ? empty('Nothing matches the filters', ui.value ? 'No pick is certain enough right now. New odds usually appear in the evening before the match.' : 'Change the name or the tournament, or turn a filter off.') : empty('No matches in the draws', 'Forecasts will appear with the draws of the next tournaments.')) + '</div>';
    if (over.length) h += `<div class="day"><h2>Finished</h2><span>the forecast from before the match and the result, last two days</span></div>` + block(over.slice(0, 120), true);
    $('#list').innerHTML = h;
  }

  // ---------------------------------------------------------------- one match
  const more = ([first, p], l) => { const i = l - first; return i < 0 ? 1 : i >= p.length ? 0 : p[i] / 1000; };
  async function pageMatch(id) {
    if (!detail.has(id)) {
      view.innerHTML = '<div class="loading">Loading the match…</div>';
      try { detail.set(id, await getJson(`data/match-${id}.json`)); } catch { view.innerHTML = '<a class="back" href="#/">← Matches</a>' + empty('The data of this match is gone', 'Details are kept from the draw until two days after the match.'); return; }
      if (route()[1] !== id) return;
    }
    const d = detail.get(id), m = { ...d, ...(D.matches.find(x => String(x.mid) === id) || {}) }, value = open(m) ? Rules.pick(m, mine(), tax(), D.rules) : null, fav = m.model >= .5 ? 1 : 2, [A, B] = d.players, over = m.state === 'post';
    const side = (p, s) => `<div class="${fav === s ? 'fav' : ''}"><h2>${esc(p.name)}</h2><p>${[country(p.nation), m['seed' + s] ? 'seed ' + m['seed' + s] : ''].filter(Boolean).join(', ')}</p><div class="big">${pct(s === 1 ? m.model : 1 - m.model)}</div></div>`;
    const fair = s => { const p = m.fair == null ? (s === 1 ? m.model : 1 - m.model) : s === 1 ? m.fair : 1 - m.fair; return odds(1 / p); };
    let h = `<a class="back" href="#/">← Matches</a><div class="card" style="margin-top:12px"><div class="meta">${court(m.surf)}<div><b>${esc(m.event)}</b><p class="sub">${esc([m.round, place(m)].filter(Boolean).join(', '))}</p></div><span class="right">${m.state === 'in' ? `<span class="tag live"${tipOf('live')}>live or waiting for the result</span>` : over ? `<span class="tag"${tipOf('done')}>final: ${esc(m.score)}</span>` : m.starts ? `<b class="num">${dmy(m.starts)}, ${time(m.starts)}</b>` : '<span class="dim">hour not known yet</span>'}</span></div>
      <div class="duel">${side(A, 1)}${side(B, 2)}</div><div class="split"><i class="${fav === 1 ? 'fav' : ''}" style="width:${m.model * 100}%"></i><i class="${fav === 2 ? 'fav' : ''}" style="flex:1"></i></div>
      <div class="facts"><div><span>${word('Market', 'market')}</span><b>${m.market == null ? 'no odds' : pct(m.market) + ' / ' + pct(1 - m.market)}</b></div><div><span>${word('Model with market', 'fair')}</span><b>${m.fair == null ? '–' : pct(m.fair) + ' / ' + pct(1 - m.fair)}</b></div><div><span>${word('Fair odds', 'fairOdds')}</span><b>${fair(1)} / ${fair(2)}</b></div><div><span>${word('Win in two sets', 'straight')}</span><b>${pct(d.sets[0])} / ${pct(d.sets[3])}</b></div></div>
      ${m.state !== 'pre' ? '<p class="note">The last forecast before the start. It does not change during the match.</p>' : ''}${(m.new || []).some(Boolean) ? `<p class="note warn">${[A, B].filter((_, i) => m.new[i]).map(p => esc(p.name)).join(' and ')}: fewer than ${D.rules.matches} matches in the database. Such a forecast is uncertain, so there will be no pick here.</p>` : m.wait && m.state === 'pre' ? '<p class="note">There are no Pinnacle odds yet. At ATP, WTA and Challenger tournaments a pick can appear only once they are there.</p>' : ''}</div>`;
    if (value) h += `<div style="height:16px"></div>` + pickCard({ ...value, m });
    h += offers(m, value) + `<div class="grid"><div class="stack">${reasons(d, A, B)}${lines(d, m)}</div><div class="stack">${compare(A, B, m)}${meetings(d, A, B)}</div></div><div class="grid">${lastGames(A)}${lastGames(B)}</div>`;
    view.innerHTML = h;
  }
  function offers(m, value) {
    if (m.state !== 'pre') return '';
    if (!m.odds.length) return `<div class="card empty"><strong>Nobody has odds for this match yet</strong>They usually appear in the evening before. The site checks every half an hour.</div>`;
    const ev = (q, s) => { const b = D.books[q.book], p = s === 1 ? m.fair : 1 - m.fair; return p * q['k' + s] * (1 - (b.polish ? tax() : 0)) - 1; };
    return `<div class="card"><h3>Odds</h3><p class="sub">The first row is the market\'s chance with the margin removed. Below, next to the odds, is their expected value${cfg.tax ? ', at Polish bookmakers after the 12% tax' : ', without tax'}.</p><div class="scroll"><table><thead><tr>${th('Bookmaker', 'Who gives the odds. The small number is the margin he keeps.')}<th>${esc(last(m.name1))}</th><th>${esc(last(m.name2))}</th></tr></thead><tbody><tr class="clean"><td><b>${word('No margin', 'netOdds')}</b><small>${net(m).rough ? 'average of the Polish ones, rough' : 'from the odds of ' + net(m).from}</small></td>${[1, 2].map(s => `<td><span class="odds net">${netOdds(net(m), s)}</span> <span class="by dim">${pct(1 / net(m)['k' + s], 1)}</span></td>`).join('')}</tr>${Object.keys(D.books).map(k => m.odds.find(q => q.book === k)).filter(Boolean).map(q => `<tr><td><b>${D.books[q.book].name}</b><small>${word('margin', 'margin')} ${pct(margin(q), 1)}${D.books[q.book].polish ? '' : ', ' + word('to compare', 'compareOnly')}</small></td>${[1, 2].map(s => { const v = value && value.side === s && value.book === q.book, e = ev(q, s); return `<td>${chip(q['k' + s], v)} <span class="by ${e > 0 ? 'pos' : 'dim'}"${tipOf(evTip(s === 1 ? m.fair : 1 - m.fair, q['k' + s], e, D.books[q.book].polish && cfg.tax))}>${spct(e)}</span></td>`; }).join('')}</tr>`).join('')}</tbody></table></div></div>`;
  }
  function reasons(d, A, B) {
    const r = Object.entries(d.reasons), top = Math.max(1, ...r.map(([, v]) => Math.abs(v)));
    return `<div class="card"><h3>${word('Where this forecast comes from', 'why')}</h3><p class="sub">What moves the chance towards which player, and how strongly.</p><div class="whead"><span></span><span><span>${esc(last(A.name))}</span><span>${esc(last(B.name))}</span></span></div>${r.map(([, v], i) => { const w = Math.abs(v) / top * 48, [name, tip] = WHY[i]; return `<div class="why"><span>${word(name, tip)}</span><span class="axis" role="img" aria-label="${name}: ${Math.abs(v) < .02 ? 'no effect' : 'in favour of ' + esc((v > 0 ? A : B).name)}"><i class="${v > 0 ? 'l' : ''}" style="${v > 0 ? 'right' : 'left'}:50%;width:${w}%"></i></span></div>`; }).join('')}</div>`;
  }
  function compare(A, B, m) {
    const line = (label, a, b, f, high = true) => `<div class="cmp"><b class="${a == null || b == null || (a > b) === high || a === b ? '' : 'dim'}">${f(a)}</b><span>${label}</span><b class="${a == null || b == null || (b > a) === high || a === b ? '' : 'dim'}">${f(b)}</b></div>`;
    const bal = x => x[0] + x[1] ? x[0] / (x[0] + x[1]) : null, two = (label, a, b) => { const x = bal(a), y = bal(b), t = v => v[0] + '–' + v[1]; return `<div class="cmp"><b class="${x >= y ? '' : 'dim'}">${t(a)}</b><span>${label}</span><b class="${y >= x ? '' : 'dim'}">${t(b)}</b></div>`; };
    const surf = m.surf === 2 ? 'clay' : 'hard', whole = v => v == null ? '–' : num(v), rest = v => v == null ? '–' : v > 60 ? '60+' : String(v);
    return `<div class="card"><h3>Comparison</h3><p class="sub">A rating as in chess: 400 points more means about 10 to 1.</p><div style="margin-top:8px"><div class="cmp names"><b>${esc(A.name)}</b><b>${esc(B.name)}</b></div>${line(m.surf === 2 ? word('Rating on clay', 'ratingClay') : word('Rating on hard', 'ratingHard'), A.rating[surf], B.rating[surf], whole)}${line(m.surf === 2 ? word('Rating on hard', 'ratingHard') : word('Rating on clay', 'ratingClay'), A.rating[surf === 'clay' ? 'hard' : 'clay'], B.rating[surf === 'clay' ? 'hard' : 'clay'], whole)}${two(word('Record, 12 months', 'year'), A.year, B.year)}${two(word('On this surface', 'surface'), A.surface, B.surface)}${line(word('Points won on serve', 'serve'), A.serve, B.serve, v => pct(v))}${line(word('Points won on return', 'ret_'), A.ret, B.ret, v => pct(v))}${line(word('Days since the last match', 'rest'), A.rest, B.rest, rest)}${line(word('Games in the last 7 days', 'week'), A.week, B.week, whole, false)}</div></div>`;
  }
  const meetings = (d, A, B) => `<div class="card"><h3>${word('Head to head', 'meetings')}</h3>${d.meetings.length ? `<p class="sub">${esc(last(A.name))} ${d.meetings.filter(x => x[1]).length}–${d.meetings.filter(x => !x[1]).length} ${esc(last(B.name))}</p><div class="scroll"><table class="last"><tbody>${d.meetings.map(([day, won, sc, ev, s]) => `<tr><td><span class="name"><b>${esc(won ? A.name : B.name)}</b><small><i class="swatch s${s}"></i>${esc(ev)}, ${dmy(day + 'T12:00')} ${day.slice(0, 4)}</small></span></td><td>${esc(sc)}</td></tr>`).join('')}</tbody></table></div>` : `<p class="sub">They have not played each other yet.</p>`}</div>`;
  const lastGames = p => `<div class="card"><h3>${esc(p.name)}: ${word('last matches', 'lastGames')}</h3>${p.last.length ? `<div class="scroll"><table class="last wrap"><tbody>${p.last.map(([day, won, opp, sc, ev, s, ret]) => `<tr><td><span style="display:flex;gap:10px;align-items:center"><span class="dot${won ? '' : ' l'}" data-tip="${won ? 'Won' : 'Lost'} against ${esc(opp)} on ${SURF[s]}.">${won ? 'W' : 'L'}</span><span class="name"><b>${esc(opp)}</b><small><i class="swatch s${s}"></i>${esc(ev)}, ${dmy(day + 'T12:00')}</small></span></span></td><td>${esc(sc)}${ret ? `<small${tipOf('ret')}>retired</small>` : ''}</td></tr>`).join('')}</tbody></table></div>` : '<p class="sub">No matches in the database.</p>'}</div>`;

  function lines(d, m) {
    const middle = ([first, p]) => first + p.findIndex(x => x < 500), c = ui.calc[d.mid] ??= { kind: 'total', line: { total: middle(d.total) - .5, hcp: .5 - middle(d.margin) } };
    const kinds = { total: 'Total games', hcp: 'Game handicap: ' + last(m.name1) }, s = d.sets;
    return `<div class="card"><h3>Sets and games</h3><div class="scroll" style="margin-bottom:0;padding-bottom:0"><table><thead><tr><th></th>${th('2–0', 'straight')}${th('2–1', 'three')}${th('1st set', 'first')}</tr></thead><tbody><tr><td><b>${esc(last(m.name1))}</b></td><td>${pct(s[0])}</td><td>${pct(s[1])}</td><td>${pct(d.first)}</td></tr><tr><td><b>${esc(last(m.name2))}</b></td><td>${pct(s[3])}</td><td>${pct(s[2])}</td><td>${pct(1 - d.first)}</td></tr></tbody></table></div>
      <h3 style="margin-top:20px">${word('Your line', 'calc')}</h3><p class="sub">Fair odds for total games and the game handicap at any bookmaker.${d.short ? ' Instead of a 3rd set a tie-break to 10 is played here, counted as one game.' : ''}</p>
      <div class="calc" data-calc="${d.mid}"><select aria-label="Type of bet" data-k="kind">${Object.entries(kinds).map(([k, n]) => `<option value="${k}"${k === c.kind ? ' selected' : ''}>${esc(n)}</option>`).join('')}</select><button class="step" data-step="-1" aria-label="Less">−</button><input type="text" inputmode="text" data-k="line" aria-label="Line" value="${c.line[c.kind]}"><button class="step" data-step="1" aria-label="More">+</button></div><div class="answers" data-answers>${answers(d, m, c)}</div></div>`;
  }
  function answers(d, m, c) {
    const l = c.line[c.kind], whole = l === Math.floor(l), hl = v => (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v);
    let over, under, names;
    if (c.kind === 'total') { over = more(d.total, Math.floor(l)); under = 1 - more(d.total, whole ? l - 1 : Math.floor(l)); names = ['Over ' + l, 'Under ' + l]; }
    else { const x = -l; over = more(d.margin, Math.floor(x)); under = 1 - more(d.margin, whole ? x - 1 : Math.floor(x)); names = [`${last(m.name1)} ${hl(l)}`, `${last(m.name2)} ${hl(-l)}`]; }
    return [[names[0], over, under], [names[1], under, over]].map(([n, p, q], i) => `<div class="${(i ? p > q : p >= q) ? 'lead2' : ''}"><span>${esc(n)}</span><b>${pct(p, 1)}</b><small>${word('fair odds', 'fairOdds')} ${p > .001 ? odds(1 + q / p) : '–'}</small></div>`).join('') + (over + under < .9985 ? `<p class="sub" style="grid-column:1/-1">Exactly this number: ${pct(1 - over - under, 1)}, the stake comes back.</p>` : '');
  }

  // ---------------------------------------------------------------- picks
  const settings = () => `<div class="card how"><div><b>${word('Tax', 'tax')}</b>${seg('tax', cfg.tax ? 1 : 0, [[1, 'after 12% tax'], [0, 'no tax']], 'Tax')}</div><div><b>${word('My bookmakers', 'books')}</b>${polish().map(k => `<label class="check"><input type="checkbox" data-book="${k}"${mine().includes(k) ? ' checked' : ''}>${D.books[k].name}</label>`).join('')}</div></div>`;
  function pickCard(p) {
    const m = p.m, who = m['name' + p.side], wild = p.ev > .5;
    const others = Object.keys(D.books).map(k => m.odds.find(q => q.book === k)).filter(q => q && q.book !== p.book);
    return `<article class="card pick"><div><p class="what">${word(esc(who) + ' to win', 'The bet wins when this player wins the match. After a retirement or a walkover the pick counts as a refund here; some bookmakers settle retirements differently.')}</p><p class="where"><a href="#/match/${m.mid}">${esc(m.name1)} – ${esc(m.name2)}</a><br>${esc(m.event)}, ${SURF[m.surf]}${m.starts ? `, ${dayName(dayOf(m))[0].toLowerCase()} ${time(m.starts)}` : ''}</p></div>
      <div class="price"><b${tipOf('price')}>${odds(p.odds)}</b><small>${D.books[p.book].name}</small></div>
      <div class="row3 num"><div><span>${word('EV', 'ev')}</span><b class="pos"${tipOf(evTip(p.fair, p.odds, p.ev, cfg.tax))}>${spct(p.ev)}</b></div><div><span>${word('Model', 'model')}</span><b>${pct(p.model)}</b></div><div><span>${word('Market', 'market')}</span><b>${pct(p.market)}</b></div><div><span>${word('Fair', 'fair')}</span><b>${pct(p.fair)}</b></div><div><span>${word('Stake', 'stake')}</span><b>${num(p.units, 1)}u</b></div></div>
      ${wild ? '<p class="note warn" style="grid-column:1/-1;margin-top:8px">These odds are suspiciously high. Check at the bookmaker that it is really this match and that nobody has withdrawn.</p>' : ''}
      <div class="go"><span class="offers"><span>${word('Good down to', 'limit')} <b>${odds(Math.ceil(p.limit * 100) / 100)}</b></span><span>${word('No margin', 'netOdds')} <b class="num">${netOdds(net(m), p.side)}</b> (${net(m).from})</span>${others.map(q => `<span>${D.books[q.book].name} <b class="num">${odds(q['k' + p.side])}</b></span>`).join('')}</span><a class="btn" href="${esc(D.books[p.book].url)}" target="_blank" rel="noopener">Open ${D.books[p.book].name}</a></div></article>`;
  }
  function pagePicks() {
    const list = livePicks(), r = D.rules;
    view.innerHTML = head('Value picks', 'Bookmaker odds that are higher than the fair odds.' + (list.length ? ` Now ${list.length} ${plural(list.length, 'pick', 'picks')}, ${num(list.reduce((n, p) => n + p.units, 0), 1)}u in total.` : '')) + settings() + (list.length ? list.map(pickCard).join('') : empty('No pick is certain enough right now', (cfg.tax ? 'The 12% tax eats most chances. ' : '') + 'Most picks appear in the evening, when bookmakers put up odds for the next day.')) +
      `<p style="margin:14px 2px"><a href="#/history"><b>History of picks →</b></a></p><div class="card"><h3>How a pick is made</h3><ol class="steps"><li><div><b>Fair chance (“Fair”)</b><p>The model joined with the market. In ITF matches the model counts more the further away the match is, because the odds are only settling; just before the start the market knows more.</p></div></li><li><div><b>EV</b><p>The average profit as a share of the stake if the fair chance is exact. A single pick still often loses.</p></div></li><li><div><b>Tax</b><p>Polish bookmakers take 12% off every stake, so odds of 2.00 work like 1.76. Switch to “no tax” if you play where it is not taken.</p></div></li><li><div><b>Only the surer ones</b><p>A pick needs an EV of at least ${pct(Rules.least(tax(), r))}, a chance to win of at least ${pct(r.min_chance)} and ${r.matches} matches of both players in the database. Odds from ${odds(r.min_odds)} to ${odds(r.max_odds)}. At ATP, WTA and Challenger tournaments the market counts more, because it knows these players better, and a pick waits for the Pinnacle odds.</p></div></li><li><div><b>Stake</b><p>An eighth of the Kelly stake, at most ${num(r.stake[1])} units per pick and about ${num(r.day)} per day. One unit is 1% of the bankroll.</p></div></li></ol></div>`;
  }

  // ---------------------------------------------------------------- players
  async function pagePlayers() {
    if (!PLAYERS) {
      view.innerHTML = '<div class="loading">Loading players…</div>';
      try { PLAYERS = (await getJson('data/players.json')).players.map(([pid, name, nat, women, hard, clay, w, l, day]) => ({ pid, name, nat, women, hard, clay, w, l, day, key: norm(name) })); } catch { view.innerHTML = head('Players') + empty('The list could not be loaded', 'Try to refresh the page.'); return; }
      if (route()[0] !== 'players') return;
    }
    view.innerHTML = head('Players', `The rating of everyone who has played in the last 12 months: ${num(PLAYERS.length)} players. 400 points more means about 10 to 1.`) +
      `<div class="card"><h3>${word('Who would win', 'duel')}</h3><p class="sub">Any pair, also outside the matches of today. A quick estimate from the ratings alone, without form and fatigue.</p><div class="calc">${[0, 1].map(i => `<span class="find"><input type="text" autocomplete="off" data-find="${i}" placeholder="${i ? 'Second player' : 'First player'}" aria-label="${i ? 'Second player' : 'First player'}" value="${esc(ui.duel[i]?.name || '')}"><span class="hits" hidden></span></span>`).join('')}${seg('dsurf', ui.surf, [[0, 'Hard'], [2, 'Clay']], 'Surface')}</div><div class="answers" id="duel">${duel()}</div></div>
      <div class="tools">${seg('list', ui.list, [[0, 'Men'], [1, 'Women']], 'List')}<input type="search" id="pq" placeholder="Find a player" aria-label="Find a player"></div><div class="card" id="ptable">${playerTable('')}</div>`;
  }
  function duel() {
    const [a, b] = ui.duel; if (!a || !b) return '<p class="sub" style="grid-column:1/-1">Enter two names.</p>';
    if (a.pid === b.pid) return '<p class="sub" style="grid-column:1/-1">Choose two different players.</p>';
    if (a.women !== b.women) return '<p class="sub" style="grid-column:1/-1">The ratings of men and women are separate scales, so this pair cannot be compared.</p>';
    const k = ui.surf === 2 ? 'clay' : 'hard', p = 1 / (1 + 10 ** ((b[k] - a[k]) / 400));
    return [[a, p], [b, 1 - p]].map(([x, q], i) => `<div class="${(i ? q > .5 : q >= .5) ? 'lead2' : ''}"><span>${esc(x.name)}</span><b>${pct(q)}</b><small>${word('fair odds', 'fairOdds')} ${odds(1 / q)}, rating ${num(x[k])}</small></div>`).join('');
  }
  function playerTable(q) {
    const w = norm(q).split(/\s+/).filter(Boolean), all = PLAYERS.filter(p => p.women === +ui.list), rank = new Map(all.map((p, i) => [p.pid, i + 1])), rows = (w.length ? all.filter(p => w.every(x => p.key.includes(x))) : all).slice(0, 100);
    return rows.length ? `<p class="sub">${w.length ? 'Matching players.' : 'The top hundred. The search knows everyone.'}</p><div class="scroll"><table><thead><tr>${th('Player', 'player')}${th('Hard', 'hard')}${th('Clay', 'clay')}${th('Record, 12 months', 'year', 'wide')}${th('Last match', 'lastMatch', 'wide')}</tr></thead><tbody>${rows.map(p => `<tr><td><span class="dim num" style="display:inline-block;min-width:44px">${rank.get(p.pid)}.</span><b>${esc(p.name)}</b> <span class="nat">${esc(p.nat)}</span></td><td><b>${num(p.hard)}</b></td><td>${num(p.clay)}</td><td class="wide">${p.w}–${p.l}</td><td class="wide">${dmy(p.day + 'T12:00')}</td></tr>`).join('')}</tbody></table></div>` : '<div class="empty"><strong>Nobody like that has played in the last 12 months</strong>Check the spelling or switch the list.</div>';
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
    return `<div class="card"><h3>${word('Profit in units', 'chart')}</h3><p class="sub">Running total after every day, the same picks with two ways of staking.</p><div class="legend"><span><i class="f"></i>Flat 1u: <b>${signed(f, 2)}u</b></span><span><i class="k"></i>Kelly: <b>${signed(k, 2)}u</b></span></div><div class="curve"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Running profit: flat stake ${signed(f, 2)}u, Kelly ${signed(k, 2)}u">${grid}<path class="k" d="${path('k')}"/><path class="f" d="${path('f')}"/><text x="${x(1)}" y="${H - 6}" text-anchor="${days.length > 1 ? 'start' : 'end'}">${day(days[0])}</text>${days.length > 1 ? `<text x="${W - R}" y="${H - 6}" text-anchor="end">${day(days[days.length - 1])}</text>` : ''}</svg></div></div>`;
  }
  function sense(t) {
    const need = 200, lo = t.roi - t.half, hi = t.roi + t.half;
    const [cls, name, why] = !t.n ? ['', 'Not known yet', 'The first picks settle after their matches.'] : t.n < need ? ['', `Too early, ${t.n} of ${need} picks`, 'With so few picks the result depends mostly on luck.'] : lo > 0 ? ['won', 'Looks real so far', 'The profit is bigger than luck would easily explain.'] : hi < 0 ? ['lost', 'Does not pay so far', 'The loss is bigger than bad luck would easily explain.'] : ['', 'Cannot tell yet', 'The result is within ordinary good and bad luck.'];
    const r = (n, v, s) => `<tr><td><span class="name"><b>${n}</b><small>${s}</small></span></td><td>${v}</td></tr>`;
    return `<div class="card"><h3>Is the edge real?</h3><p class="verdict"><span class="tag ${cls}"${tipOf('verdict')}>${name}</span> ${why}</p><table class="wrap"><tbody>${r(word('ROI with 1u stakes', 'roi'), t.n ? `<b class="${tone(t.roi)}">${spct(t.roi)}</b>` : '–', t.hope != null ? `the model expected ${spct(t.hope)}` : 'next to what the model expected')}${r(word('Likely range', 'range'), t.n >= 30 ? `${spct(lo, 0)} to ${spct(hi, 0)}` : '–', t.n >= 30 ? 'the more picks, the narrower' : 'from 30 picks')}${r(word('Odds against the last market price (CLV)', 'clv'), t.closing == null ? '–' : `<b class="${tone(t.closing)}">${spct(t.closing)}</b>`, t.closing == null ? 'what the pick was worth at the start' : `plus in ${pct(t.up)} of ${num(t.ncl)} picks`)}</tbody></table><p class="note">The last row tells the soonest: when it is plus, the market agrees with the model before the results can show it. Counted without tax.</p></div>`;
  }
  const RESULT = Object.fromEntries([['won', 'won', 'won', 'tWon'], ['lost', 'lost', 'lost', 'tLost'], ['void', '', 'refund', 'tVoid'], ['pending', '', 'pending', 'tPending']].map(([k, cls, name, t]) => [k, `<span class="tag ${cls}"${tipOf(t)}>${name}</span>`]));
  // which part of the history is shown
  const SPANS = [['all', 'All time'], ['today', 'Today'], ['yesterday', 'Yesterday'], ['week', 'Last 7 days'], ['month', 'Last 30 days'], ['dates', 'Choose dates']];
  const today = () => ymd(Date.now()), dayOfPick = p => ymd(p.starts || p.at);
  const plusDays = (d, n) => new Date(Date.parse(d + 'T12:00:00Z') + n * 864e5).toISOString().slice(0, 10), within = (d, [a, b]) => (!a || d >= a) && (!b || d <= b);
  const firstDay = () => [...D.history.map(dayOfPick), ...Object.keys(D.record?.days || {})].reduce((a, b) => b < a ? b : a, today());
  // picks can already wait for tomorrow
  const lastDay = () => D.history.map(dayOfPick).reduce((a, b) => b > a ? b : a, today());
  /* the first and the last day shown; an empty one means no limit */
  function span() {
    const t = today(), h = ui.h, back = { today: [0, 0], yesterday: [1, 1], week: [6, 0], month: [29, 0] }[h.span];
    return back ? back.map(n => plusDays(t, -n)) : h.span === 'dates' ? (h.from && h.to && h.from > h.to ? [h.to, h.from] : [h.from, h.to]) : ['', ''];
  }
  const TOURS = [['', 'All tournaments'], ['itf', 'ITF'], ['ch', 'Challenger'], ['big', 'ATP and WTA'], ['men', 'Men'], ['women', 'Women']];
  const tourOf = p => /^[MW]\d+\b/.test(p.event) ? 'itf' : /^CH\d*\b/.test(p.event) ? 'ch' : 'big';
  const wanted = p => (!ui.h.kind || (ui.h.kind === 'men' ? !p.women : ui.h.kind === 'women' ? !!p.women : tourOf(p) === ui.h.kind)) && (!ui.h.book || p.book === ui.h.book) && (!ui.h.q || norm([p.name1, p.name2, p.event].join(' ')).includes(norm(ui.h.q)));
  const ORDER = { new: null, old: (a, b) => a.starts < b.starts ? -1 : 1, win: (a, b) => b.gain * b.stake - a.gain * a.stake, loss: (a, b) => a.gain * a.stake - b.gain * b.stake, odds: (a, b) => b.odds - a.odds, ev: (a, b) => b.hope - a.hope, stake: (a, b) => b.stake - a.stake };
  const filtered = () => ui.h.span !== 'all' || ui.hist === 'value' && !!(ui.h.kind || ui.h.book || ui.h.q);
  const select = (key, label, items) => `<select data-h="${key}" aria-label="${label}">${items.map(([k, n]) => `<option value="${esc(k)}"${k === ui.h[key] ? ' selected' : ''}>${esc(n)}</option>`).join('')}</select>`;
  /* the chosen days in words and how much is left of everything */
  function found(n, all, one, many) {
    const [a, b] = span(), f = d => new Date(d + 'T12:00:00Z').toLocaleDateString('en-GB', { weekday: a === b ? 'long' : undefined, day: 'numeric', month: a === b ? 'long' : 'short', timeZone: 'UTC' });
    const days = a && a === b ? f(a) : a && b ? f(a) + ' – ' + f(b) : a ? 'from ' + f(a) : b ? 'until ' + f(b) : 'All days';
    return `<p class="found"><b>${days}</b><span>${n === all ? '' : num(n) + ' of '}${num(all)} ${plural(all, one, many)}</span>${filtered() ? '<button type="button" data-clear>Clear filters</button>' : ''}</p>`;
  }
  function filters() {
    const h = ui.h, [lo, hi] = [firstDay(), lastDay()], date = (k, n) => `<label class="date"><span>${n}</span><input type="date" data-h="${k}" value="${h[k]}" min="${lo}" max="${hi}"></label>`;
    return `<div class="card hfilter"><div class="spans" role="group" aria-label="Days">${word('Days', 'span')}${SPANS.map(([k, n]) => `<button type="button" class="pill${h.span === k ? ' on' : ''}" aria-pressed="${h.span === k}" data-span="${k}">${n}</button>`).join('')}</div>${h.span === 'dates' ? `<div class="tools">${date('from', 'From')}${date('to', 'To')}</div>` : ''}${ui.hist === 'value' ? `<div class="tools">${select('kind', 'Tournaments', TOURS)}${select('book', 'Bookmaker', [['', 'All bookmakers'], ...[...new Set(book().map(p => p.book))].sort().map(k => [k, D.books[k]?.name || k])])}<input type="search" data-h="q" placeholder="Player or tournament" aria-label="Player or tournament" value="${esc(h.q)}"></div>` : ''}</div>`;
  }
  const sorting = list => `<div class="tools">${select('result', 'Result', [['', 'All results'], ...[['won', 'Won'], ['lost', 'Lost'], ['void', 'Refunds']].map(([k, n]) => [k, `${n} (${list.filter(p => p.status === k).length})`])])}${select('sort', 'Order', [['new', 'Newest first'], ['old', 'Oldest first'], ['win', 'Biggest profit'], ['loss', 'Biggest loss'], ['odds', 'Highest odds'], ['ev', 'Highest EV'], ['stake', 'Highest stake']])}</div>`;
  const historyBody = () => { $('#hbody').innerHTML = ui.hist === 'value' ? historyValue() : historyModel(); };
  function historyValue() {
    const days = span(), every = book(), all = every.filter(p => within(dayOfPick(p), days) && wanted(p)), done = all.filter(p => p.status === 'won' || p.status === 'lost').sort(ORDER.old), t = tally(done), top = found(all.length, every.length, 'pick', 'picks'), wait = all.filter(p => p.status === 'pending'), closed = all.filter(p => p.status !== 'pending'), shown = closed.filter(p => !ui.h.result || p.status === ui.h.result), dash = '–';
    if (!all.length && filtered()) return top + empty('No picks here', 'There was no pick on these days that fits the filters. Choose other days or clear the filters.');
    const line = p => {
      const end = p.status === 'won' || p.status === 'lost', how = (u, v) => tipOf(p.status === 'won' ? `Stake ${u}u × (odds ${odds(p.odds)}${cfg.tax ? ' × 0.88 after tax' : ''} − 1) = ${signed(v, 2)}u.` : `The bet lost, so the whole stake of ${u}u is gone.`);
      const score = p.score ? ', ' + esc(p.score).split(' ').map(x => `<span class="set">${x}</span>`).join(' ') : '', from = p.hope != null ? tipOf(`At these odds the model expected an EV of ${spct(p.hope)}.${p.closing != null ? ` Against the last market price the odds were ${spct(p.closing)}.` : ''}`) : '';
      return `<tr><td><span class="name"><b>${esc(p['name' + p.side])}</b><small>vs ${esc(p['name' + (3 - p.side)])}, ${esc(p.event)}, ${dmy(p.starts)}${score}${p.ret ? ` <span${tipOf('ret')}>ret.</span>` : ''}</small></span></td><td${from}>${odds(p.odds)}<small>${D.books[p.book]?.name || esc(p.book)}</small></td><td${p.status === 'pending' ? '' : ' class="wide"'}>${num(p.stake, 1)}</td><td class="wide">${RESULT[p.status]}</td>${end ? `<td class="${tone(p.gain)}"${how('1', p.gain)}>${signed(p.gain, 2)}</td><td class="${tone(p.gain)}"${how(num(p.stake, 1), p.gain * p.stake)}>${signed(p.gain * p.stake, 2)}<small class="thin">of ${num(p.stake, 1)}u</small></td>` : p.status === 'void' ? '<td class="dim">refund</td><td class="dim">refund</td>' : '<td class="wide"></td><td class="wide"></td>'}</tr>`;
    };
    const table = (xs, cls = '') => `<div class="scroll"><table class="wrap"><thead><tr>${th('Pick', 'pick')}${th('Odds', 'pickOdds')}${th('Stake', 'stake', cls ? '' : 'wide')}${th('Result', 'result', 'wide')}${th('1u', 'flat', cls)}${th('Kelly', 'kelly', cls)}</tr></thead><tbody>${xs.map(line).join('')}</tbody></table></div>`;
    const system = (n, s, staked, profit, roi, drop) => `<tr><td><span class="name"><b>${n}</b><small>${s}</small></span></td><td class="wide">${t.n ? num(staked, 1) + 'u' : dash}</td><td class="${tone(profit)}">${t.n ? signed(profit, 2) + 'u' : dash}</td><td class="${tone(roi)}">${t.n ? spct(roi) : dash}</td><td>${t.n ? (drop ? '−' : '') + num(drop, 2) + 'u' : dash}</td></tr>`;
    let h = top + `<div class="stats">${stat('Settled picks', t.n, t.n ? `${t.won} won (${pct(t.won / t.n)})` : 'the first ones after the matches', 'settled')}${stat('Profit, 1u stakes', t.n ? signed(t.flat, 2) + 'u' : dash, t.n ? 'ROI ' + spct(t.roi) : '1u is 1% of the bankroll', 'flat')}${stat('Profit, Kelly', t.n ? signed(t.kelly, 2) + 'u' : dash, t.n ? 'ROI ' + spct(t.kroi) : 'the stake depends on the edge', 'kelly')}${stat('Pending', wait.length, wait.length ? num(wait.reduce((n, p) => n + p.stake, 0), 1) + 'u in total' : 'none right now', 'waiting')}</div><div style="height:16px"></div>`;
    if (t.n && (!filtered() || new Set(done.map(dayOfPick)).size > 1)) h += curve(done);
    h += `<div class="grid"><div class="card"><h3>Comparison of stakes</h3><p class="sub">The same picks, two ways of staking. ROI is the profit divided by the units staked.</p><div class="scroll"><table class="wrap"><thead><tr>${th('System', 'system')}${th('Staked', 'staked', 'wide')}${th('Profit', 'profit')}${th('ROI', 'roi')}${th('Drawdown', 'drop')}</tr></thead><tbody>${system(word('Flat', 'sFlat'), '1u on every pick', t.n, t.flat, t.roi, t.drop)}${system(word('Kelly', 'sKelly'), 'more when the edge is bigger', t.staked, t.kelly, t.kroi, t.kdrop)}</tbody></table></div><p class="note">Drawdown: the biggest loss from the highest point, so the losing run you had to sit through.</p></div>${sense(t)}</div>`;
    if (wait.length) h += `<div class="card"><h3>${word('Pending', 'waiting')}</h3>${table([...wait].reverse(), 'wide')}</div>`;
    h += closed.length ? `<div class="card"><h3>${word('Settled picks', 'settled')}</h3><p class="sub">Profit in units: with a fixed stake of 1u and with the Kelly stake.${shown.length > 200 ? ` The first 200 of ${shown.length}.` : ''}</p>${sorting(closed)}${shown.length ? table((ORDER[ui.h.sort] ? [...shown].sort(ORDER[ui.h.sort]) : shown).slice(0, 200)) : '<p class="sub">No picks with this result.</p>'}</div>` : wait.length ? '' : empty('The history of picks starts today', 'Every pick is saved here by itself and settled after the match.');
    return h + '<p class="note">Every pick is saved at the best odds from the moment it first appeared, also the lost ones and those that later left the list. A retirement or a walkover is a refund: the stake comes back and the pick counts neither in the profit nor in the share of wins. Some bookmakers settle retirements differently, mainly after a full set.</p>';
  }
  function historyModel() {
    const days = span(), every = Object.entries(D.record?.days || {}), list = every.filter(([d]) => within(d, days)).sort((a, b) => a[0] < b[0] ? 1 : -1), add = xs => xs.reduce((a, [, v]) => a.map((x, i) => x + v[i]), [0, 0, 0, 0, 0, 0, 0]);
    const [n, right, , priced, ...sums] = add(list), top = found(n, add(every)[0], 'match', 'matches'), over = D.matches.filter(m => m.state === 'post' && within(dayOf(m), days)).reverse();
    if (!n && !over.length && filtered()) return top + empty('No finished matches here', 'Choose other days or clear the filters.');
    let h = top + `<div class="stats">${stat('Finished matches', num(n), filtered() ? 'in the chosen days' : 'since the start of the site', 'graded')}${stat('Winners named', n ? pct(right / n, 1) : '–', n && filtered() ? `${num(right)} of ${num(n)}` : `in tests ${pct(D.report.recent.model.accuracy, 1)}`, 'accuracy')}</div><div style="height:16px"></div>`;
    if (priced) h += `<div class="card"><h3>${word('Model, market and both together', 'blend')}</h3><p class="sub">The average error of the chances (log loss) in ${num(priced)} matches with odds. Lower is better.</p><div class="scroll"><table><thead><tr><th></th>${th('Model', 'logloss')}${th('Market', 'logloss')}${th('Both', 'logloss')}</tr></thead><tbody><tr><td>Match winner</td>${sums.map(x => `<td>${num(x / priced, 4)}</td>`).join('')}</tr></tbody></table></div></div>`;
    if (list.length > 1) h += `<div class="card"><h3>Day by day</h3><div class="scroll"><table><thead><tr><th>Day</th>${th('Matches', 'graded')}${th('Accuracy', 'accuracy')}${th('Log loss', 'logloss')}</tr></thead><tbody>${list.slice(0, 60).map(([d, v]) => `<tr><td>${new Date(d + 'T12:00').toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' })}</td><td>${num(v[0])}</td><td>${pct(v[1] / v[0], 1)}</td><td>${num(v[2] / v[0], 4)}</td></tr>`).join('')}</tbody></table></div></div>`;
    return h + (over.length ? `<div class="card"><h3>Matches</h3><p class="sub">Single matches are kept for two days. The numbers above cover all the chosen days.</p><div class="scroll"><table class="wrap"><thead><tr><th>Match</th>${th('Forecast', 'forecast')}${th('Score', 'final', 'wide')}${th('Named', 'named', 'wide')}</tr></thead><tbody>${over.slice(0, 200).map(m => { const f = m.model >= .5 ? 1 : 2, ok = (m.result ? 1 : 2) === f; return `<tr><td><span class="name"><b>${esc(m.name1)} – ${esc(m.name2)}</b><small>${esc(m.event)}</small></span></td><td>${esc(last(m['name' + f]))} ${pct(Math.max(m.model, 1 - m.model))}<small class="thin ${ok ? 'pos">correct' : 'neg">wrong'}</small></td><td class="wide">${esc(m.score)}</td><td class="wide">${named(ok)}</td></tr>`; }).join('')}</tbody></table></div></div>` : n ? '' : empty('Nothing has finished yet', 'Forecasts are saved before every match and checked after it.'));
  }
  function pageHistory() {
    view.innerHTML = head('History', ui.hist === 'value' ? 'Whether betting the picks from the list pays.' : 'How often the model names the winner, also in matches without a pick.') + `<div class="tools" style="margin-top:0;margin-bottom:14px">${seg('hist', ui.hist, [['value', 'Value picks'], ['model', 'Model accuracy']], 'Part of the history')}${ui.hist === 'value' ? seg('tax', cfg.tax ? 1 : 0, [[1, 'after 12% tax'], [0, 'no tax']], 'Tax') : ''}</div>` + (ui.hist === 'value' ? `<p style="margin:0 0 14px"><a class="btn" target="_blank" rel="noopener" href="https://view.officeapps.live.com/op/view.aspx?src=${encodeURIComponent('https://xtydan.github.io/TydanTennisEdge/tennisedge-typy.xlsx')}">Open in Excel</a></p>` : '') + filters() + '<div id="hbody"></div>';
    historyBody();
  }

  // ---------------------------------------------------------------- model
  function pageModel() {
    const R = D.report, n = R.recent, tr = (name, x) => `<tr><td>${name}</td><td>${pct(x.accuracy, 1)}</td><td>${num(x.log_loss, 4)}</td></tr>`;
    const versus = (name, x) => x ? `<h3 style="margin-top:20px">Matches with ${name} odds</h3><p class="sub">${num(x.matches)} matches since ${n.since}, archived odds without the margin.</p><div class="scroll" style="margin-bottom:0"><table><thead><tr>${th('Forecast by', 'who')}${th('Accuracy', 'accuracy')}${th('Log loss', 'logloss')}</tr></thead><tbody>${tr('Model', x.model)}${tr(name, x.market)}${tr(`<b>${word('Model with market', 'both')}</b>`, x.fair)}</tbody></table></div>` : '';
    const bets = R.bets.filter(b => b.taxed === cfg.tax), all = bets.at(-1), rare = all?.matches && all.bets ? Math.round(all.matches / all.bets) : 0;
    let h = head('Model', `Trained on ${num(D.itf_known)} ITF matches and ${num(D.matches_known - D.itf_known)} matches of the higher tours since 2017.`);
    const steps = `<div class="card"><h3>From results to a chance</h3><ol class="steps">
      <li><div><b>The whole web of matches at once</b><p>The rating of every player is fitted together with the ratings of all his or her opponents. Not only who won counts, but also games and points. Newer matches count more.</p></div></li>
      <li><div><b>Several memories</b><p>Separate ratings with a short and a long memory, and separate ones for clay and hard courts. The trained model decides which to trust when.</p></div></li>
      <li><div><b>Form and fatigue</b><p>Results above and below what was expected, breaks, games played in the last days, retirements, experience.</p></div></li>
      <li><div><b>New players</b><p>They start from a value typical for such debuts: level of the tournament, qualifying, wild card, country.</p></div></li>
      <li><div><b>Sets and games</b><p>The match is played out point by point, so that it agrees with the chance to win and with how much the serve matters here.</p></div></li></ol></div>`;
    const test = `<div class="card"><h3>${word('Test on real matches', 'testYear')}</h3><p class="sub">Every year is forecast by a model that has only seen earlier years. Log loss: lower is better.</p><div class="scroll" style="margin-bottom:0"><table><thead><tr>${th(`${n.since}–${R.years.at(-1).year}`, 'who')}${th('Accuracy', 'accuracy')}${th('Log loss', 'logloss')}</tr></thead><tbody>${tr('<b>Model</b>', n.model)}${tr(word('Elo (simple ranking)', 'elo'), n.elo)}</tbody></table></div>${versus('Pinnacle', n.pinnacle)}${versus('Marathonbet', n.marathon)}</div>`;
    const honest = `<div class="card"><h3>${word('Does 70% mean 70%?', 'honest')}</h3><p class="sub">Bar: how often the favourite won. Line: what the model gave.</p>${R.calibration.map(c => `<div class="cal"${tipOf(`The model gave these favourites ${pct(c.predicted, 1)} on average and ${pct(c.actual, 1)} of them won, in ${num(c.matches)} matches.`)}><span>${c.range.replace('-', '–')}</span><span class="track"><i style="width:${c.actual * 100}%"></i><u style="left:calc(${c.predicted * 100}% - 1px)"></u></span><span>${pct(c.actual, 1)} of ${num(c.matches)}</span></div>`).join('')}</div>`;
    const years = `<div class="card"><h3>Year by year</h3><div class="scroll"><table><thead><tr>${th('Year', 'testYear')}${th('Matches', 'testMatches')}${th('Accuracy', 'accuracy')}${th('Log loss', 'logloss')}</tr></thead><tbody>${R.years.map(y => `<tr><td>${y.year}</td><td>${num(y.matches)}</td><td>${pct(y.accuracy, 1)}</td><td>${num(y.log_loss, 4)}</td></tr>`).join('')}</tbody></table></div></div>`;
    const s = R.sets, sets = `<div class="card"><h3>Sets and games</h3><p class="sub">The forecast next to what happened, ${num(s.matches)} matches.</p><div class="scroll"><table><thead><tr><th></th>${th('Forecast', 'setsPredicted')}${th('Reality', 'setsActual')}</tr></thead><tbody><tr><td>Matches won 2–0</td><td>${pct(s.straight.predicted, 1)}</td><td>${pct(s.straight.actual, 1)}</td></tr><tr><td>Average number of games</td><td>${num(s.games.predicted, 1)}</td><td>${num(s.games.actual, 1)}</td></tr>${s.over.map(o => `<tr><td>Over ${o.line} games</td><td>${pct(o.predicted, 1)}</td><td>${pct(o.actual, 1)}</td></tr>`).join('')}</tbody></table></div></div>`;
    h += `<div class="grid"><div class="stack">${steps}${honest}${years}</div><div class="stack">${test}${sets}</div></div>`;
    h += `<div class="card"><div class="meta"><h3>The rules of picks on old odds</h3><span class="right">${seg('tax', cfg.tax ? 1 : 0, [[1, 'after 12% tax'], [0, 'no tax']], 'Tax')}</span></div><p class="sub">Odds as at a Polish bookmaker: the opinion of Pinnacle and Marathonbet with a margin of 10%. 1u on every pick. ${rare ? `There is one pick for about ${num(rare)} matches with odds.` : ''}</p><div class="scroll"><table><thead><tr>${th('Year', 'testYear')}${th('Picks', 'testPicks')}${th('Won', 'testWon')}${th('Average odds', 'testOdds', 'wide')}${th('Expected ROI', 'testExpected', 'wide')}${th('ROI', 'testRoi')}</tr></thead><tbody>${bets.map(b => `<tr><td>${b.year === 'all' ? '<b>All</b>' : b.year}</td><td>${num(b.bets)}</td><td>${pct(b.won)}</td><td class="wide">${odds(b.odds)}</td><td class="wide">${spct(b.expected)}</td><td class="${tone(b.roi)}">${spct(b.roi)} <span class="dim">±${num(b.half * 100, 0)}</span></td></tr>`).join('')}</tbody></table></div><p class="note warn">This is the upper limit, not a promise, because nobody knows at what hour these odds were on offer. In 958 matches from December 2026 with an exact history of prices, the market later moved towards the pick in 85% of cases. At the closing price, picks without tax were worth about 6% more than they cost, and after tax about 3% less. So the edge is early and without tax. Bookmakers also have low limits on ITF matches and restrict accounts that win. The real test is the History page.</p></div>`;
    h += `<div class="card"><h3>Data sources</h3><p class="sub">As of the last refresh, ${ago(D.generated_at)}. Model last trained on ${dmy(D.trained_at)}.</p><div class="srcs">${D.sources.map((x, i) => `<div class="src${x.ok ? '' : ' bad'}"><i></i><div><b>${word(esc(x.name), i ? 'bookSource' : 'draws')}</b> <span>${esc(x.note)}</span></div></div>`).join('')}</div></div>`;
    view.innerHTML = h;
  }

  // ---------------------------------------------------------------- frame
  // 401: logged out in the meantime; the server answers the page itself with the login form and then leads back here
  async function getJson(url) { const r = await fetch(url, { cache: 'no-cache' }); if (r.status === 401) location.reload(); if (!r.ok) throw new Error(r.status); return r.json(); }
  // the addresses were Polish before 2 January 2027; links on Discord and bookmarks keep working
  const OLD = { mecz: 'match', typy: 'picks', zawodnicy: 'players', historia: 'history' };
  const route = () => decodeURIComponent(location.hash.replace(/^#\/?/, '')).split('/').filter(Boolean).map(x => OLD[x] || x).concat('').slice(0, 3);
  function status() {
    const old = (Date.now() - new Date(D.generated_at)) / 60000 > 100, el = $('#fresh'); el.className = 'fresh ' + (old ? 'old' : 'ok'); el.dataset.tip = TIPS.fresh; $('span', el).textContent = (innerWidth < 860 ? '' : 'Odds: ') + ago(D.generated_at);
    const n = livePicks().length, c = $('#pickCount'); c.hidden = !n; c.textContent = n;
  }
  const TITLES = { picks: 'Picks', players: 'Players', history: 'History', model: 'Model' };
  function render(top = true) {
    const [r, a] = route(), page = { match: () => pageMatch(a), picks: pagePicks, players: pagePlayers, history: pageHistory, model: pageModel }[r] || pageMatches, tab = TITLES[r] ? r : 'matches';
    document.querySelectorAll('.tabs a').forEach(x => { x.classList.toggle('on', x.dataset.tab === tab); x.dataset.tab === tab ? x.setAttribute('aria-current', 'page') : x.removeAttribute('aria-current'); });
    document.title = (TITLES[r] ? TITLES[r] + ' · ' : '') + 'TENNISEDGE';
    if (top) scrollTo(0, 0);
    page(); status();
  }
  function again() { const y = scrollY; render(false); scrollTo(0, y); hint.again(); }
  const parse = v => { const x = parseFloat(String(v).replace(',', '.').replace('−', '-').replace('+', '')); return isFinite(x) ? Math.round(x * 2) / 2 : 0; };
  function setLine(box, change) {
    const id = box.dataset.calc, c = ui.calc[id], d = detail.get(id), i = $('input', box); if (!c || !d) return;
    if (change.kind) { c.kind = change.kind; } else c.line[c.kind] = change.step ? parse(i.value) + change.step : parse(i.value);
    if (c.kind === 'total') c.line.total = Math.max(0, c.line.total);
    i.value = String(c.line[c.kind]); $('[data-answers]', box.parentElement).innerHTML = answers(d, d, c);
  }
  /* the filters of History: the days are buttons, the rest are fields */
  function chooseDays(k) {
    const y = scrollY;
    if (!k) Object.assign(ui.h, { span: 'all', from: '', to: '', kind: '', book: '', q: '' });
    else { ui.h.span = k; if (k === 'dates') { ui.h.from ||= firstDay(); ui.h.to ||= lastDay(); } }
    pageHistory(); scrollTo(0, y); $(`[data-span="${ui.h.span}"]`)?.focus({ preventScroll: true });
  }
  function setFilter(t) {
    const k = t.dataset.h; if (ui.h[k] === t.value || t.type === 'date' && t.value && t.value < '2020') return;       // nothing new, or a year that is still being typed
    ui.h[k] = t.value; const y = scrollY, inside = $('#hbody').contains(t); historyBody(); scrollTo(0, y); if (inside) $(`#hbody [data-h="${k}"]`)?.focus({ preventScroll: true });
  }
  view.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    const s = b.dataset, focus = q => $(q)?.focus({ preventScroll: true });
    if (s.span || s.clear != null) chooseDays(s.span);
    else if (s.step) setLine(b.closest('[data-calc]'), { step: +s.step });
    else if (s.sex != null) { ui.sex = s.sex; again(); focus(`[data-sex="${s.sex}"]`); }
    else if (s.tax != null) { cfg.tax = s.tax === '1'; keepCfg(); again(); focus(`[data-tax="${s.tax}"]`); }
    else if (s.hist) { ui.hist = s.hist; again(); focus(`[data-hist="${s.hist}"]`); }
    else if (s.list != null) { ui.list = +s.list; again(); focus(`[data-list="${s.list}"]`); }
    else if (s.dsurf != null) { ui.surf = +s.dsurf; again(); focus(`[data-dsurf="${s.dsurf}"]`); }
    else if (s.take) { const [i, pid] = s.take.split(':').map(Number); ui.duel[i] = PLAYERS.find(p => p.pid === pid); $(`[data-find="${i}"]`).value = ui.duel[i].name; b.parentElement.hidden = true; $('#duel').innerHTML = duel(); }
  });
  view.addEventListener('change', e => {
    const t = e.target;
    if (t.dataset.h) setFilter(t);
    else if (t.id === 'net') { cfg.net = t.checked; keepCfg(); listMatches(); }
    else if (t.id === 'priced' || t.id === 'value') { ui[t.id] = t.checked; listMatches(); }
    else if (t.dataset.book) { const on = new Set(mine()); t.checked ? on.add(t.dataset.book) : on.delete(t.dataset.book); cfg.books = on.size ? [...on] : null; keepCfg(); again(); }
    else if (t.closest('[data-calc]')) setLine(t.closest('[data-calc]'), t.dataset.k === 'kind' ? { kind: t.value } : {});
  });
  view.addEventListener('input', e => {
    const t = e.target;
    if (t.dataset.h === 'q') setFilter(t);
    else if (t.id === 'q') { ui.q = t.value; listMatches(); }
    else if (t.id === 'pq') $('#ptable').innerHTML = playerTable(t.value);
    else if (t.dataset.find) {
      const i = +t.dataset.find, w = norm(t.value).split(/\s+/).filter(Boolean), box = t.nextElementSibling, hits = w.length && w.join('').length > 1 ? PLAYERS.filter(p => w.every(x => p.key.includes(x))).slice(0, 7) : [];
      ui.duel[i] = null; $('#duel').innerHTML = duel(); box.hidden = !hits.length; box.innerHTML = hits.map(p => `<button type="button" data-take="${i}:${p.pid}"><span>${esc(p.name)}</span><small>${esc(p.nat)}, ${p.women ? 'W' : 'M'}, ${num(p.hard)}</small></button>`).join('');
    }
  });
  document.addEventListener('click', e => { if (!e.target.closest('.find')) document.querySelectorAll('.hits').forEach(x => { x.hidden = true; }); });
  // do not redraw under the user's fingers
  async function refresh() { try { const d = await getJson('data/index.json'); if (d.generated_at === D.generated_at) return; D = d; PLAYERS = null; detail.clear(); const el = document.activeElement; if (el && view.contains(el) && /INPUT|SELECT/.test(el.tagName)) status(); else again(); } catch { /* keep what is on the page */ } }
  /* One bubble for the whole page. A mouse gets it over the word, the keyboard on focus, a finger by tapping a word that does nothing else. */
  const hint = (() => {
    const box = $('#hint'); let on = null, timer = 0, at = null, byKey = false;
    const hide = () => { clearTimeout(timer); on?.removeAttribute('aria-describedby'); on = null; byKey = false; box.hidden = true; };
    const show = el => {
      if (on && on !== el) on.removeAttribute('aria-describedby');
      on = el; box.textContent = el.closest('[data-tip]').dataset.tip; box.hidden = false; box.style.left = box.style.top = '0'; el.setAttribute('aria-describedby', 'hint');
      const r = el.getBoundingClientRect(), b = box.getBoundingClientRect(), roof = innerWidth < 860 ? 8 : ($('.bar').contains(el) ? 0 : $('.bar').getBoundingClientRect().bottom + 6), above = r.top - b.height - 8;
      box.style.left = Math.max(8, Math.min(document.documentElement.clientWidth - b.width - 8, r.left + r.width / 2 - b.width / 2)) + 'px'; box.style.top = (above >= roof ? above : r.bottom + 8) + 'px';
    };
    const word = t => t.closest?.('[data-tip]');
    document.addEventListener('pointerover', e => { if (e.pointerType !== 'mouse') return; const el = word(e.target); if (el === on && el) return; clearTimeout(timer); if (!el) { if (!byKey) hide(); return; } const quick = !box.hidden; timer = setTimeout(() => { if (el.isConnected) { byKey = false; show(el); } }, quick ? 60 : 280); });
    document.addEventListener('pointermove', e => { if (e.pointerType === 'mouse') at = [e.clientX, e.clientY]; });
    document.addEventListener('pointerdown', e => { if (e.pointerType === 'mouse') hide(); });
    document.documentElement.addEventListener('pointerleave', hide);
    document.addEventListener('click', e => { if (e.pointerType === 'mouse') return; const el = word(e.target), busy = e.target.closest('a, button, label, select, tr[data-row]'); if (!el || busy && busy.contains(el)) { hide(); return; } if (el === on) hide(); else show(el); });
    document.addEventListener('focusin', e => { const el = e.target; if (el.matches('[tabindex="0"]') && word(el) && el.matches(':focus-visible')) { byKey = true; show(el); } });
    document.addEventListener('focusout', () => { if (byKey) hide(); });
    document.addEventListener('keydown', e => { if (e.key === 'Escape') hide(); });
    addEventListener('scroll', hide, { passive: true, capture: true });
    // new prices redraw the page: the bubble under a resting mouse stays, with the new numbers
    return { hide, again() { if (!on) return; if (on.isConnected) { return; } const el = at && word(document.elementFromPoint(...at) || document.body); hide(); if (el) show(el); } };
  })();
  addEventListener('hashchange', () => { hint.hide(); render(); });
  document.addEventListener('visibilitychange', () => { if (!document.hidden && D) refresh(); });
  // the page is on cs2edge.net and opens with an account of CS2EDGE: the same account menu as there
  const acct = $('#acct'), abtn = $('.abtn', acct), menu = $('.amenu', acct), me = (path, method) => fetch(path, { method, headers: { 'X-CS2EDGE': '1' } });
  const unfold = on => { menu.hidden = !on; abtn.setAttribute('aria-expanded', on); };
  me('/api/me', 'GET').then(r => r.ok ? r.json() : null).then(u => {
    if (!u || !u.username) { acct.hidden = true; return; }
    const admin = u.effective_role === 'admin';
    const links = [...(admin ? [['/admin', 'Admin panel']] : []), ...(u.admin_links || []).filter(l => l.url !== '/tennis/').map(l => [l.url, l.name])];
    links.splice(admin ? 2 : 0, 0, ['/', 'CS2EDGE']);           // other sites together; the server names them only to the admin
    menu.innerHTML = `<div class="ahead"><b>${esc(u.username)}</b>${admin ? '<span>Admin</span>' : ''}</div>${links.map(([url, name]) => `<a href="${esc(url)}">${esc(name)}</a>`).join('')}<a href="/login?next=tennis&change=1">Change password</a><button type="button" id="logout">Log out</button><p><a href="/terms">Terms</a> · <a href="/privacy">Privacy</a>${u.role === 'admin' ? '' : ' · <a href="/login?next=tennis&delete=1">Delete account</a>'}</p>`;
    $('#logout').addEventListener('click', () => me('/api/logout', 'POST').finally(() => { location.href = '/login?next=tennis'; }));
    abtn.addEventListener('click', () => unfold(menu.hidden));
    document.addEventListener('click', e => { if (!acct.contains(e.target)) unfold(false); });
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && !menu.hidden) { unfold(false); abtn.focus(); } });
  }).catch(() => { acct.hidden = true; });
  getJson('data/index.json').then(d => { D = d; render(); setInterval(refresh, 300000); setInterval(status, 60000); }).catch(() => { view.innerHTML = empty('The forecasts could not be loaded', 'Refresh the page in a moment. If it happens again, a new version is being published.'); });
})();
