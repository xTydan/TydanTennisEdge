"""A small invented tennis world: players of known strength who meet in weekly events. Nothing here is real data."""
import numpy as np
import pandas as pd


def matches(players: int = 60, weeks: int = 80, seed: int = 1, first_day: int = 2700) -> tuple[pd.DataFrame, np.ndarray]:
    rng = np.random.default_rng(seed)
    strength = rng.normal(0, 0.6, players)
    rows, mid = [], 1000
    for w in range(weeks):
        for women in (0, 1):
            half = np.arange(players)[np.arange(players) % 2 == women]
            field = list(rng.permutation(half)[:16])
            for ro, name in ((5, "Round of 32"), (6, "Round of 16"), (7, "Quarterfinals"), (8, "Semifinals")):
                winners = []
                for a, b in zip(field[::2], field[1::2]):
                    p = 1 / (1 + np.exp(-(strength[a] - strength[b])))                 # chance to win a game
                    g = [[0, 0], [0, 0], [0, 0]]
                    sets = [0, 0]
                    n = 0
                    while max(sets) < 2:
                        while not (max(g[n]) >= 6 and abs(g[n][0] - g[n][1]) >= 2 or max(g[n]) == 7):
                            g[n][0 if rng.random() < p else 1] += 1
                        sets[0 if g[n][0] > g[n][1] else 1] += 1
                        n += 1
                    y = int(sets[0] > sets[1])
                    g1, g2 = sum(x[0] for x in g[:n]), sum(x[1] for x in g[:n])
                    sp = int(6 * (g1 + g2) / 2)
                    share = 0.58 + 0.12 * (g1 - g2) / (g1 + g2)
                    won = [f"{x[0]}-{x[1]}" if y else f"{x[1]}-{x[0]}" for x in g[:n]]
                    k = 1 / (1 + np.exp(-3 * (strength[a] - strength[b]))) * 1.08
                    rows.append(dict(mid=mid, key=f"{'WM'[1 - women]}-{w}", event=f"{'WM'[1 - women]}15 Town", women=women, tour="ITF", cat="M15", level=15, nation="POL", city="Town", surf=2 if w % 2 else 0,
                                     start="2026-01-05", start_day=first_day + 7 * w, q=0, ro=ro, round_name=name, day=first_day + 7 * w + ro - 4, status="PC", done=1, wo=0, ret=0, p1=int(a) + 1, p2=int(b) + 1, y=y,
                                     g1=g1, g2=g2, s1=sets[0], s2=sets[1], ties=0, short=0, seed1=None, seed2=None, entry1="DA", entry2="DA", score=" ".join(won), sp1=float(sp), sw1=float(round(sp * share)),
                                     sp2=float(sp), sw2=float(round(sp * (1.16 - share))), pin1=max(1.01, 1 / k), pin2=max(1.01, 1 / (1.08 - k)), pin_total=np.nan, pin_k_over=np.nan, pin_k_under=np.nan,
                                     mar1=np.nan, mar2=np.nan, mar_total=np.nan, mar_k_over=np.nan, mar_k_under=np.nan))
                    winners.append(a if y else b)
                    mid += 1
                field = winners
    m = pd.DataFrame(rows).sort_values(["day", "start_day", "ro", "mid"], kind="stable").reset_index(drop=True)
    return m, strength


def people(players: int = 60) -> pd.DataFrame:
    first, last = ["Ada", "Bea", "Cleo", "Dora", "Ewa", "Fay", "Gia", "Hana", "Iga", "Jana"], ["Aalto", "Berg", "Costa", "Dahl", "Eklund", "Fabre"]
    return pd.DataFrame(dict(pid=range(1, players + 1), name=[f"{first[i % 10]} {last[i // 10]}" for i in range(players)], nat=["POL", "CZE", "GER"] * (players // 3), women=[i % 2 for i in range(players)]))
