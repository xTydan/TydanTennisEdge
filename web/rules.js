/* The betting rules of tennisedge/market.py in the browser, so that the list can follow the bookmakers and the tax chosen on the
   page. tests/test_rules.py compares the two. */
(root => {
  'use strict';
  const least = (tax, r) => tax ? r.min_ev_tax : r.min_ev;
  const good = (ev, odds, p, tax, r) => p >= r.min_chance && ev >= least(tax, r) && odds >= r.min_odds && odds <= r.max_odds;
  /* a part of Kelly (r.kelly) in units of 1% of the bankroll */
  function stake(p, odds, tax, r) {
    const o = odds * (1 - tax); if (o <= 1) return 0;
    const full = (p * o - 1) / (o - 1);
    return Math.round(Math.min(r.stake[1], Math.max(r.stake[0], r.kelly * full / .01)) * 10) / 10;
  }
  /* the better side of a match at the best price of the chosen bookmakers, or null */
  function pick(m, books, tax, r) {
    if (m.state !== 'pre' || m.fair == null || m.wait || (m.new || []).some(Boolean)) return null;
    let best = null;
    for (const side of [1, 2]) {
      let top = null;
      for (const q of m.odds) if (books.includes(q.book) && (!top || q['k' + side] > top['k' + side])) top = q;
      if (!top) continue;
      const odds = top['k' + side], p = side === 1 ? m.fair : 1 - m.fair, ev = p * odds * (1 - tax) - 1;
      if (good(ev, odds, p, tax, r) && (!best || ev > best.ev)) best = { mid: m.mid, side, book: top.book, odds, fair: p, model: side === 1 ? m.model : 1 - m.model, market: side === 1 ? m.market : 1 - m.market, ev, units: stake(p, odds, tax, r), limit: (1 + least(tax, r)) / p / (1 - tax) };
    }
    return best;
  }
  /* the stakes of one day are fitted into the daily budget */
  function shareOut(picks, day, r) {
    const total = {}; picks.forEach(p => { total[day(p)] = (total[day(p)] || 0) + p.units; });
    picks.forEach(p => { p.units = Math.max(.1, Math.round(p.units * Math.min(1, r.day / total[day(p)]) * 10) / 10); });
    return picks;
  }
  const api = { least, good, stake, pick, shareOut };
  if (typeof module === 'object' && module.exports) module.exports = api; else root.Rules = api;
})(this);
