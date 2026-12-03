#!/usr/bin/env python3
"""GitHub Year Wrapped data collector via authenticated `gh` CLI (zero dependencies)."""
import argparse
import base64
import json
import subprocess
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta


def mask_repo(name):
    if '/' in name:
        owner, repo = name.split('/', 1)
        return f"{owner}/{mask_repo(repo)}"
    if len(name) <= 2:
        return name[0] + '*'
    stars = '*' * min(max(len(name) - 2, 2), 6)
    return name[0] + stars + name[-1]


def gh_graphql(query):
    out = subprocess.check_output(['gh', 'api', 'graphql', '-f', f'query={query}'])
    return json.loads(out)['data']['viewer']


def main():
    ap = argparse.ArgumentParser(description='Collect GitHub Year Wrapped stats via gh CLI')
    ap.add_argument('--year', type=int, default=datetime.now().year)
    ap.add_argument('--tz-offset', type=float, default=None, help='UTC offset in hours')
    ap.add_argument('--mask-private', action='store_true', help='Mask private repo names like aimi -> a**i')
    ap.add_argument('--out', default='/tmp/github_wrapped.json')
    args = ap.parse_args()

    yr = args.year
    tz = timezone(timedelta(hours=args.tz_offset)) if args.tz_offset is not None else datetime.now().astimezone().tzinfo
    now_iso = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    to_iso = min(f'{yr}-12-31T23:59:59Z', now_iso)

    q = f'''
    query {{
      viewer {{
        login name avatarUrl
        repositories(first: 100, ownerAffiliations: [OWNER, COLLABORATOR, ORGANIZATION_MEMBER], orderBy: {{field: PUSHED_AT, direction: DESC}}) {{
          nodes {{
            nameWithOwner isPrivate isFork stargazerCount pushedAt
            primaryLanguage {{ name color }}
            languages(first: 6, orderBy: {{field: SIZE, direction: DESC}}) {{ edges {{ size node {{ name color }} }} }}
          }}
        }}
        contributionsCollection(from: "{yr}-01-01T00:00:00Z", to: "{to_iso}") {{
          totalCommitContributions totalIssueContributions totalPullRequestContributions
          totalPullRequestReviewContributions totalRepositoryContributions restrictedContributionsCount
          contributionCalendar {{ totalContributions weeks {{ contributionDays {{ date contributionCount weekday }} }} }}
          commitContributionsByRepository(maxRepositories: 30) {{
            repository {{ nameWithOwner isPrivate stargazerCount primaryLanguage {{ name color }} }}
            contributions {{ totalCount }}
          }}
          pullRequestContributionsByRepository(maxRepositories: 20) {{
            repository {{ nameWithOwner isPrivate }}
            contributions {{ totalCount }}
          }}
        }}
      }}
    }}
    '''
    v = gh_graphql(q)
    v_prev = gh_graphql(f'''
    query {{
      viewer {{
        contributionsCollection(from: "{yr-1}-01-01T00:00:00Z", to: "{yr-1}-12-31T23:59:59Z") {{
          contributionCalendar {{ totalContributions }}
        }}
      }}
    }}
    ''')

    c = v['contributionsCollection']
    cal = c['contributionCalendar']
    days = [d for w in cal['weeks'] for d in w['contributionDays']]

    # Streaks & peak
    longest = cur = 0; lrange = (None, None); cstart = None
    for d in days:
        if d['contributionCount'] > 0:
            if cur == 0: cstart = d['date']
            cur += 1
            if cur > longest: longest = cur; lrange = (cstart, d['date'])
        else:
            cur = 0
    peak = max(days, key=lambda d: d['contributionCount'])

    months = [0]*12
    for d in days:
        months[int(d['date'][5:7]) - 1] += d['contributionCount']

    wd_order = [1, 2, 3, 4, 5, 6, 0]
    wd_counts = [0]*7
    for d in days:
        wd_counts[wd_order.index(d['weekday'])] += d['contributionCount']

    # Languages & private repos
    repos_yr = [r for r in v['repositories']['nodes'] if r['pushedAt'] and r['pushedAt'] >= f'{yr}-01-01']
    lang_bytes = Counter(); lang_colors = {}
    for r in repos_yr:
        if r['isFork']: continue
        for e in r['languages']['edges']:
            nm = e['node']['name']
            if nm == 'Rich Text Format': continue
            lang_bytes[nm] += e['size']
            if e['node']['color']: lang_colors[nm] = e['node']['color']
    tot_b = sum(lang_bytes.values()) or 1
    langs = [{'name': l, 'pct': round(sz/tot_b*100, 1), 'color': lang_colors.get(l, '#94a3b8')} for l, sz in lang_bytes.most_common(7)]

    priv_repos = [r['nameWithOwner'].split('/', 1)[1] for r in repos_yr if r['isPrivate']]
    priv_out = [mask_repo(r) for r in priv_repos] if args.mask_private else priv_repos

    # Sample commit chronotype & co-authors
    hours = Counter(); prefixes = Counter(); coauthors = Counter()
    login = v['login']
    top_pub = sorted([x for x in c['commitContributionsByRepository'] if not x['repository']['isPrivate']],
                     key=lambda x: x['contributions']['totalCount'], reverse=True)
    for item in top_pub[:5]:
        repo = item['repository']['nameWithOwner']
        try:
            out_b = subprocess.check_output(['gh', 'api', f'repos/{repo}/commits?since={yr}-01-01T00:00:00Z&per_page=100'], stderr=subprocess.DEVNULL)
            for cm in json.loads(out_b):
                if (cm.get('author') or {}).get('login') != login: continue
                dt = datetime.fromisoformat(cm['commit']['author']['date'].replace('Z', '+00:00')).astimezone(tz)
                hours[dt.hour] += 1
                msg = cm['commit']['message']
                fl = msg.splitlines()[0].strip()
                if ':' in fl[:24]:
                    p = fl.split(':', 1)[0].split('(')[0].strip().lower()
                    if p.isalpha() and len(p) <= 12: prefixes[p] += 1
                for line in msg.splitlines():
                    if line.lower().startswith('co-authored-by:'):
                        coauthors[line.split(':', 1)[1].split('<')[0].strip()] += 1
        except Exception:
            pass

    # Inline avatar
    av_b64 = ''
    try:
        av_bytes = subprocess.check_output(['curl', '-sL', f"{v['avatarUrl']}&s=160"])
        av_b64 = 'data:image/jpeg;base64,' + base64.b64encode(av_bytes).decode()
    except Exception:
        pass

    result = {
        'year': yr, 'login': login, 'name': v['name'] or login, 'avatar': av_b64,
        'total': cal['totalContributions'],
        'prev_year_total': v_prev['contributionsCollection']['contributionCalendar']['totalContributions'],
        'commits_public': c['totalCommitContributions'],
        'restricted': c['restrictedContributionsCount'],
        'prs': c['totalPullRequestContributions'],
        'issues': c['totalIssueContributions'],
        'new_repos': c['totalRepositoryContributions'],
        'active_days': sum(1 for d in days if d['contributionCount'] > 0),
        'total_days': len(days),
        'longest_streak': longest, 'streak_range': lrange,
        'peak_day': peak, 'months': months, 'weekdays': wd_counts,
        'hours': [hours[h] for h in range(24)],
        'langs': langs, 'priv_repos': priv_out[:12], 'priv_count': len(priv_repos),
        'prefixes': prefixes.most_common(8), 'coauthors': coauthors.most_common(8),
        'top_public_repos': [
            {
                'name': x['repository']['nameWithOwner'],
                'commits': x['contributions']['totalCount'],
                'stars': x['repository']['stargazerCount'],
                'lang': (x['repository']['primaryLanguage'] or {}).get('name', 'Code'),
                'color': (x['repository']['primaryLanguage'] or {}).get('color', '#94a3b8'),
            }
            for x in top_pub[:8]
        ],
    }
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"Saved {args.out}: {result['total']} contributions in {yr} for @{login}")


if __name__ == '__main__':
    main()
