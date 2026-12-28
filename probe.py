import json, pathlib, re, time, datetime as dt
import requests
OUT = pathlib.Path('out'); OUT.mkdir(exist_ok=True)
UA = 'Mozilla/5.0 (compatible; TennisEdge/1.0; private research; +https://github.com/xTydan/TydanTennisEdge)'
now = dt.datetime.now(dt.timezone.utc); d1 = now + dt.timedelta(days=1)
day = lambda d: f'year={d.year}&month={d.month:02d}&day={d.day:02d}'
start = now.strftime('%Y-%m-%d+%H:%M:%S'); end = (now + dt.timedelta(days=3)).strftime('%Y-%m-%d+%H:%M:%S')
U = {
 'te_robots': 'https://www.tennisexplorer.com/robots.txt',
 'te_today': f'https://www.tennisexplorer.com/matches/?type=all&{day(now)}',
 'te_next': f'https://www.tennisexplorer.com/matches/?type=all&{day(d1)}',
 'te_results': f'https://www.tennisexplorer.com/results/?type=all&{day(now - dt.timedelta(days=1))}',
 'be_robots': 'https://www.betexplorer.com/robots.txt',
 'be_next': f'https://www.betexplorer.com/next/tennis/?{day(d1)}',
 'kambi_ub': 'https://eu-offering-api.kambicdn.com/offering/v2018/ub/listView/tennis/all/all/all/matches.json?lang=en_GB&market=GB&client_id=2&channel_id=1&useCombined=true',
 'kambi_ubpl': 'https://eu-offering-api.kambicdn.com/offering/v2018/ubpl/listView/tennis.json?lang=pl_PL&market=PL',
 'superbet': f'https://production-superbet-offer-pl.freetls.fastly.net/v2/pl-PL/events/by-date?currentStatus=active&offerState=prematch&startDate={start}&endDate={end}&sportId=2',
 'superbet2': f'https://production-superbet-offer-pl.freetls.fastly.net/sb-pl/api/v2/pl-PL/events/by-date?currentStatus=active&offerState=prematch&startDate={start}&endDate={end}&sportId=2',
 'lvbet_groups': 'https://offer.lvbet.pl/client-api/v5/sports-groups',
 'lvbet_matches': 'https://offer.lvbet.pl/client-api/v5/matches',
 'forbet': 'https://www.iforbet.pl/rest/market/categories/multi/5/events?gamesClass=major',
 'etoto': 'https://api.etoto.pl/rest/market/categories/multi/5/events?gamesClass=major',
 'betfan': 'https://api-v2.betfan.pl/api/v1/market/categories/all',
 'totalbet': 'https://totalbet.pl/dealer/api/categories',
 'betclic': 'https://www.betclic.pl/tenis-stennis',
 'betclic_api': 'https://offer.cdn.begmedia.com/api/pub/v4/sports/2?application=2&countrycode=pl&language=pl&sitecode=plpl',
 'sts': 'https://www.sts.pl/zaklady-bukmacherskie/tenis',
 'fortuna': 'https://www.efortuna.pl/zaklady-bukmacherskie/tenis',
 'kalshi_series': 'https://api.elections.kalshi.com/trade-api/v2/series?category=Sports&tags=Tennis',
 'pinnacle': 'https://guest.api.arcadia.pinnacle.com/0.1/sports/33/leagues?all=false&brandId=0',
 'bovada': 'https://www.bovada.lv/services/sports/event/coupon/events/A/description/tennis?marketFilterId=def&preMatchOnly=true&lang=en',
 'smarkets': 'https://api.smarkets.com/v3/events/?type_domain=tennis&state=upcoming&limit=100&sort=start_datetime,id',
 'matchbook': 'https://api.matchbook.com/edge/rest/events?sport-ids=9&per-page=100&include-prices=true&odds-type=DECIMAL&exchange-type=back-lay',
 'marathon': 'https://www.marathonbet.com/en/betting/Tennis+-+2398',
 'itf_db': 'https://github.com/scottypbets2-del/tennis/releases/download/data/pinsnap-2026.db',
}
s = requests.Session(); s.headers['User-Agent'] = UA; s.headers['Accept-Language'] = 'en,pl;q=0.8'
for k, u in U.items():
    t = time.time()
    try:
        r = s.get(u, timeout=30)
        b = r.content
        (OUT / k).write_bytes(b)
        head = re.sub(r'\s+', ' ', b[:260].decode('utf-8', 'replace'))
        print(f"{k}: {r.status_code} {len(b)}B {r.headers.get('content-type')} server={r.headers.get('server')} cf={r.headers.get('cf-mitigated')} {time.time()-t:.1f}s\n    {head}")
    except Exception as e:
        print(f'{k}: ERR {type(e).__name__} {str(e)[:200]}')
    time.sleep(1)
