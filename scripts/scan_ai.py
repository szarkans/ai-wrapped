#!/usr/bin/env python3
"""Read-only telemetry scanner for local AI coding harnesses (zero dependencies)."""
import argparse
import glob
import json
import os
import sqlite3
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone, timedelta

HOME = os.path.expanduser('~')


def est_tokens(text):
    """BPE-aware token estimator (~3.7 chars/tok ASCII, ~2.1 chars/tok non-ASCII)."""
    if not text:
        return 0
    if not isinstance(text, str):
        text = json.dumps(text, ensure_ascii=False)
    n = len(text)
    if n == 0:
        return 0
    ascii_n = len(text.encode('ascii', 'ignore'))
    return int(ascii_n / 3.7 + (n - ascii_n) / 2.1)


def to_local(ts, tz):
    if ts is None:
        return None
    try:
        if isinstance(ts, (int, float)):
            if ts > 1e12:
                ts /= 1000.0
            return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone(tz)
        s = str(ts).strip()
        if not s:
            return None
        if s.isdigit():
            v = int(s)
            if v > 1e12:
                v /= 1000.0
            return datetime.fromtimestamp(v, tz=timezone.utc).astimezone(tz)
        return datetime.fromisoformat(s.replace('Z', '+00:00')).astimezone(tz)
    except Exception:
        return None


def mask_name(name):
    if not name or len(name) <= 2:
        return (name[0] + '*') if name else ''
    stars = '*' * min(max(len(name) - 2, 2), 6)
    return name[0] + stars + name[-1]


def parse_claude_file(fpath):
    is_sub = '/subagents/' in fpath or 'agent-' in os.path.basename(fpath)
    proj = os.path.basename(os.path.dirname(fpath))
    if proj == 'subagents':
        proj = os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(fpath))))
    reqs = {}
    user_msgs = 0
    tool_calls = Counter()
    first_ts = None
    try:
        with open(fpath, 'r', errors='ignore') as f:
            for line in f:
                if not line or line[0] != '{':
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                ts = obj.get('timestamp')
                if ts and not first_ts:
                    first_ts = ts
                t = obj.get('type')
                if t == 'user':
                    msg = obj.get('message')
                    if isinstance(msg, dict) and isinstance(msg.get('content'), str):
                        user_msgs += 1
                elif t == 'assistant':
                    msg = obj.get('message') or {}
                    usage = msg.get('usage')
                    model = msg.get('model') or 'claude-unknown'
                    if usage and model != '<synthetic>':
                        key = obj.get('requestId') or msg.get('id') or f"{ts}_{len(reqs)}"
                        reqs[key] = (
                            model,
                            usage.get('input_tokens') or 0,
                            usage.get('output_tokens') or 0,
                            usage.get('cache_read_input_tokens') or 0,
                            usage.get('cache_creation_input_tokens') or 0,
                            (usage.get('output_tokens_details') or {}).get('thinking_tokens') or 0,
                            ts,
                        )
                    content = msg.get('content')
                    if isinstance(content, list):
                        for b in content:
                            if isinstance(b, dict) and b.get('type') == 'tool_use':
                                tool_calls[b.get('name') or 'unknown'] += 1
    except Exception:
        pass
    return (is_sub, proj, first_ts, user_msgs, list(reqs.values()), dict(tool_calls))


def parse_codex_file(fpath):
    model = None
    cwd = None
    first_ts = None
    max_total = 0
    best = (0, 0, 0, 0, 0)
    tool_calls = Counter()
    user_msgs = 0
    try:
        with open(fpath, 'r', errors='ignore') as f:
            for line in f:
                if not line or line[0] != '{':
                    continue
                if not any(k in line for k in ('token_count', 'turn_context', 'session_meta', 'function_call', 'user_message')):
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                ts = obj.get('timestamp')
                if ts and not first_ts:
                    first_ts = ts
                t = obj.get('type')
                p = obj.get('payload') or {}
                if t == 'session_meta':
                    cwd = p.get('cwd') or cwd
                elif t == 'turn_context':
                    model = p.get('model') or model
                    cwd = p.get('cwd') or cwd
                elif t == 'event_msg':
                    pt = p.get('type')
                    if pt == 'user_message':
                        user_msgs += 1
                    elif pt == 'token_count':
                        tu = (p.get('info') or {}).get('total_token_usage') or {}
                        tot = tu.get('total_tokens') or 0
                        if tot > max_total:
                            max_total = tot
                            best = (
                                tu.get('input_tokens') or 0,
                                tu.get('output_tokens') or 0,
                                tu.get('cached_input_tokens') or 0,
                                tu.get('reasoning_output_tokens') or 0,
                                tot,
                            )
                elif t == 'response_item' and p.get('type') == 'function_call':
                    tool_calls[p.get('name') or 'unknown'] += 1
    except Exception:
        pass
    return (model or 'codex-unknown', cwd or '', first_ts, user_msgs, best, dict(tool_calls))


def parse_omp_file(fpath):
    models = Counter()
    first_ts = None
    cur_model = 'omp-unknown'
    inp = out = cr = cw = 0
    cost = 0.0
    user_msgs = 0
    tool_calls = Counter()
    cwd = os.path.basename(os.path.dirname(fpath))
    try:
        with open(fpath, 'r', errors='ignore') as f:
            for line in f:
                if not line or line[0] != '{':
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                ts = obj.get('timestamp')
                if ts and not first_ts:
                    first_ts = ts
                t = obj.get('type')
                if t == 'model_change' and obj.get('model'):
                    cur_model = obj['model']
                elif t == 'message':
                    msg = obj.get('message') or {}
                    role = msg.get('role')
                    if role == 'user':
                        user_msgs += 1
                    elif role == 'assistant':
                        m = msg.get('model') or cur_model
                        u = msg.get('usage') or {}
                        if u:
                            i_t = u.get('input') or u.get('inputTokens') or u.get('input_tokens') or 0
                            o_t = u.get('output') or u.get('outputTokens') or u.get('output_tokens') or 0
                            cr_t = u.get('cacheRead') or u.get('cache_read_input_tokens') or 0
                            cw_t = u.get('cacheWrite') or u.get('cache_creation_input_tokens') or 0
                            c_v = u.get('cost')
                            if isinstance(c_v, dict):
                                cost += c_v.get('total') or 0.0
                            elif isinstance(c_v, (int, float)):
                                cost += c_v
                            inp += i_t; out += o_t; cr += cr_t; cw += cw_t
                            models[m] += (i_t + o_t + cr_t + cw_t)
                        content = msg.get('content')
                        if isinstance(content, list):
                            for b in content:
                                if isinstance(b, dict) and b.get('type') in ('toolCall', 'tool_use'):
                                    tool_calls[b.get('name') or 'unknown'] += 1
    except Exception:
        pass
    return (cwd, first_ts, user_msgs, inp, out, cr, cw, cost, dict(models), dict(tool_calls))


def main():
    ap = argparse.ArgumentParser(description='Scan local AI coding harnesses for Year Wrapped')
    ap.add_argument('--year', type=int, default=datetime.now().year)
    ap.add_argument('--tz-offset', type=float, default=None, help='UTC offset in hours (default: local system TZ)')
    ap.add_argument('--mask-private', action='store_true', help='Mask workspace/project names')
    ap.add_argument('--out', default='/tmp/ai_wrapped.json')
    args = ap.parse_args()

    tz = timezone(timedelta(hours=args.tz_offset)) if args.tz_offset is not None else datetime.now().astimezone().tzinfo
    yr = args.year

    summary = {
        'year': yr,
        'harnesses': {},
        'relics': [],
        'daily_sessions': Counter(),
        'daily_tokens': Counter(),
        'monthly_sessions': Counter(),
        'monthly_tokens': Counter(),
        'hours': Counter(),
        'models_tokens': Counter(),
        'tools': Counter(),
        'projects': Counter(),
        'biggest_sessions': [],
    }

    def add_proj(p):
        if not p:
            return
        name = os.path.basename(p.rstrip('/')) or p
        summary['projects'][mask_name(name) if args.mask_private else name] += 1

    # 1. Claude Code
    cfiles = glob.glob(os.path.join(HOME, '.claude/projects/**/*.jsonl'), recursive=True)
    if cfiles:
        c_main = c_sub = c_inp = c_out = c_cr = c_cw = c_think = c_user = c_reqs = 0
        with ProcessPoolExecutor() as ex:
            for is_sub, proj, fts, umsgs, reqs, tcs in ex.map(parse_claude_file, cfiles, chunksize=64):
                if not reqs and umsgs == 0:
                    continue
                if is_sub: c_sub += 1
                else: c_main += 1
                c_user += umsgs
                for k, v in tcs.items(): summary['tools'][k] += v
                sess_tok = 0
                for model, inp, out, cr, cw, think, rts in reqs:
                    c_reqs += 1
                    c_inp += inp; c_out += out; c_cr += cr; c_cw += cw; c_think += think
                    tot = inp + out + cr + cw
                    sess_tok += tot
                    summary['models_tokens'][model] += tot
                    dt = to_local(rts, tz)
                    if dt and dt.year == yr:
                        dstr = dt.strftime('%Y-%m-%d')
                        summary['daily_tokens'][dstr] += tot
                        summary['monthly_tokens'][dstr[:7]] += tot
                        summary['hours'][dt.hour] += 1
                dt0 = to_local(fts, tz)
                if dt0 and dt0.year == yr and not is_sub:
                    summary['daily_sessions'][dt0.strftime('%Y-%m-%d')] += 1
                    summary['monthly_sessions'][dt0.strftime('%Y-%m')] += 1
                    add_proj(proj)
                if sess_tok > 0:
                    summary['biggest_sessions'].append(('Claude Code', mask_name(proj) if args.mask_private else proj, sess_tok, (fts or '')[:10]))
        summary['harnesses']['Claude Code'] = {
            'sessions': c_main, 'subagents': c_sub, 'user_prompts': c_user, 'api_calls': c_reqs,
            'input': c_inp, 'output': c_out, 'cache_read': c_cr, 'cache_write': c_cw, 'thinking': c_think,
            'total_tokens': c_inp + c_out + c_cr + c_cw, 'method': 'exact',
        }

    # 2. OpenAI Codex
    xfiles = glob.glob(os.path.join(HOME, '.codex/sessions/**/*.jsonl'), recursive=True)
    if xfiles:
        x_sess = x_inp = x_out = x_cr = x_reas = x_tot = x_user = 0
        with ProcessPoolExecutor() as ex:
            for model, cwd, fts, umsgs, usage, tcs in ex.map(parse_codex_file, xfiles, chunksize=32):
                inp, out, cached, reas, tot = usage
                if tot == 0 and umsgs == 0:
                    continue
                x_sess += 1; x_user += umsgs
                x_inp += inp; x_out += out; x_cr += cached; x_reas += reas; x_tot += tot
                for k, v in tcs.items(): summary['tools'][k] += v
                summary['models_tokens'][model] += tot
                dt0 = to_local(fts, tz)
                if dt0 and dt0.year == yr:
                    dstr = dt0.strftime('%Y-%m-%d')
                    summary['daily_sessions'][dstr] += 1
                    summary['monthly_sessions'][dstr[:7]] += 1
                    summary['daily_tokens'][dstr] += tot
                    summary['monthly_tokens'][dstr[:7]] += tot
                    summary['hours'][dt0.hour] += max(1, umsgs)
                add_proj(cwd)
                if tot > 0:
                    pn = os.path.basename(cwd.rstrip('/')) or 'codex'
                    summary['biggest_sessions'].append(('OpenAI Codex', mask_name(pn) if args.mask_private else pn, tot, (fts or '')[:10]))
        summary['harnesses']['OpenAI Codex'] = {
            'sessions': x_sess, 'user_prompts': x_user, 'input': x_inp, 'output': x_out,
            'cache_read': x_cr, 'reasoning': x_reas, 'total_tokens': x_tot, 'method': 'exact',
        }

    # 3. OMP (oh-my-pi)
    ofiles = glob.glob(os.path.join(HOME, '.omp/agent/sessions/**/*.jsonl'), recursive=True)
    if ofiles:
        o_sess = o_inp = o_out = o_cr = o_cw = o_user = 0; o_cost = 0.0
        with ProcessPoolExecutor() as ex:
            for cwd, fts, umsgs, inp, out, cr, cw, cost, mods, tcs in ex.map(parse_omp_file, ofiles, chunksize=32):
                tot = inp + out + cr + cw
                if tot == 0 and umsgs == 0:
                    continue
                o_sess += 1; o_user += umsgs
                o_inp += inp; o_out += out; o_cr += cr; o_cw += cw; o_cost += cost
                for m, v in mods.items(): summary['models_tokens'][m] += v
                for k, v in tcs.items(): summary['tools'][k] += v
                dt0 = to_local(fts, tz)
                if dt0 and dt0.year == yr:
                    dstr = dt0.strftime('%Y-%m-%d')
                    summary['daily_sessions'][dstr] += 1
                    summary['monthly_sessions'][dstr[:7]] += 1
                    summary['daily_tokens'][dstr] += tot
                    summary['monthly_tokens'][dstr[:7]] += tot
                    summary['hours'][dt0.hour] += max(1, umsgs)
                add_proj(cwd)
                if tot > 0:
                    summary['biggest_sessions'].append(('OMP (oh-my-pi)', mask_name(cwd) if args.mask_private else cwd, tot, (fts or '')[:10]))
        summary['harnesses']['OMP (oh-my-pi)'] = {
            'sessions': o_sess, 'user_prompts': o_user, 'input': o_inp, 'output': o_out,
            'cache_read': o_cr, 'cache_write': o_cw, 'total_tokens': o_inp + o_out + o_cr + o_cw,
            'cost_usd': round(o_cost, 2), 'method': 'exact',
        }

    # 4. OpenCode
    oc_db = os.path.join(HOME, '.local/share/opencode/opencode.db')
    if os.path.exists(oc_db):
        con = sqlite3.connect(f"file:{oc_db}?mode=ro", uri=True)
        oc_sess = oc_inp = oc_out = oc_cr = oc_cw = oc_reas = 0; oc_cost = 0.0
        for sid, directory, model_j, ti, to, tr, tcr, tcw, cost, tc in con.execute(
            "SELECT id, directory, model, tokens_input, tokens_output, tokens_reasoning, tokens_cache_read, tokens_cache_write, cost, time_created FROM session"
        ):
            oc_sess += 1
            ti = ti or 0; to = to or 0; tr = tr or 0; tcr = tcr or 0; tcw = tcw or 0; cost = cost or 0.0
            oc_inp += ti; oc_out += to; oc_reas += tr; oc_cr += tcr; oc_cw += tcw; oc_cost += cost
            tot = ti + to + tcr + tcw
            m_name = 'opencode-unknown'
            if model_j:
                try: m_name = json.loads(model_j).get('id') or m_name
                except Exception: m_name = str(model_j)
            if tot > 0: summary['models_tokens'][m_name] += tot
            dt0 = to_local(tc, tz)
            if dt0 and dt0.year == yr:
                dstr = dt0.strftime('%Y-%m-%d')
                summary['daily_sessions'][dstr] += 1
                summary['monthly_sessions'][dstr[:7]] += 1
                summary['daily_tokens'][dstr] += tot
                summary['monthly_tokens'][dstr[:7]] += tot
                summary['hours'][dt0.hour] += 1
            add_proj(directory)
        con.close()
        summary['harnesses']['OpenCode'] = {
            'sessions': oc_sess, 'input': oc_inp, 'output': oc_out, 'cache_read': oc_cr,
            'cache_write': oc_cw, 'reasoning': oc_reas, 'total_tokens': oc_inp + oc_out + oc_cr + oc_cw,
            'cost_usd': round(oc_cost, 2), 'method': 'exact',
        }

    # 5. Devin CLI (num_tokens_preceding + BPE output/reasoning)
    dev_db = os.path.join(HOME, '.local/share/devin/cli/sessions.db')
    if os.path.exists(dev_db):
        con = sqlite3.connect(f"file:{dev_db}?mode=ro", uri=True)
        sess_meta = {}
        d_sess = 0
        for sid, wd, model, ca in con.execute("SELECT id, working_directory, model, created_at FROM sessions"):
            d_sess += 1
            sess_meta[sid] = (model or 'swe-2-high', ca, wd or '')
            dt0 = to_local(ca, tz)
            if dt0 and dt0.year == yr:
                summary['daily_sessions'][dt0.strftime('%Y-%m-%d')] += 1
                summary['monthly_sessions'][dt0.strftime('%Y-%m')] += 1
                summary['hours'][dt0.hour] += 1
            add_proj(wd)
        dev_by_sess = defaultdict(list)
        for sid, msg_j, ca, meta_j in con.execute("SELECT session_id, chat_message, created_at, metadata FROM message_nodes ORDER BY session_id, node_id"):
            dev_by_sess[sid].append((msg_j, ca, meta_j))
        d_tools = con.execute("SELECT count(*) FROM tool_call_state").fetchone()[0]
        d_sub = con.execute("SELECT count(*) FROM subagent_heads").fetchone()[0]
        con.close()

        d_in = d_out = d_reas = d_turns = 0
        for sid, nodes in dev_by_sess.items():
            model, sess_ca, wd = sess_meta.get(sid, ('swe-2-high', None, ''))
            ctx = 0; s_tot = 0; s_dt = to_local(sess_ca, tz)
            for msg_j, ca, meta_j in nodes:
                try: msg = json.loads(msg_j)
                except Exception: continue
                meta = {}
                if meta_j:
                    try: meta = json.loads(meta_j) or {}
                    except Exception: pass
                if meta.get('num_tokens_preceding') is not None:
                    ctx = int(meta['num_tokens_preceding'])
                content = msg.get('content', '')
                reas_txt = msg.get('reasoning_content') or msg.get('reasoning') or msg.get('thinking') or ''
                tc_tok = est_tokens(msg.get('tool_calls') or '')
                r_tok = est_tokens(reas_txt)
                if isinstance(content, list):
                    c_tok = 0
                    for b in content:
                        if isinstance(b, dict) and ('think' in b.get('type', '') or 'reason' in b.get('type', '')):
                            r_tok += est_tokens(b)
                        else:
                            c_tok += est_tokens(b)
                else:
                    c_tok = est_tokens(content)
                if msg.get('role') == 'assistant':
                    d_turns += 1
                    out_t = c_tok + r_tok + tc_tok
                    d_in += ctx; d_out += out_t; d_reas += r_tok
                    turn_tot = ctx + out_t; s_tot += turn_tot
                    summary['models_tokens'][model] += turn_tot
                    dt = to_local(ca, tz) or s_dt
                    if dt and dt.year == yr:
                        dstr = dt.strftime('%Y-%m-%d')
                        summary['daily_tokens'][dstr] += turn_tot
                        summary['monthly_tokens'][dstr[:7]] += turn_tot
                    ctx += c_tok + tc_tok
                else:
                    ctx = (c_tok + 4000) if meta.get('summarized_from') else (ctx + c_tok + tc_tok)
            if s_tot > 0:
                pn = os.path.basename(wd.rstrip('/')) or sid
                summary['biggest_sessions'].append(('Devin CLI', mask_name(pn) if args.mask_private else pn, s_tot, s_dt.strftime('%Y-%m-%d') if s_dt else ''))
        summary['tools']['Devin Tools'] += d_tools
        summary['harnesses']['Devin CLI'] = {
            'sessions': d_sess, 'subagents': d_sub, 'turns': d_turns, 'tool_calls': d_tools,
            'input': d_in, 'output': d_out, 'reasoning': d_reas, 'total_tokens': d_in + d_out,
            'method': 'num_tokens_preceding+bpe',
        }

    # 6. Antigravity (AGY)
    afiles = glob.glob(os.path.join(HOME, '.gemini/antigravity-cli/brain/*/.system_generated/logs/transcript_full.jsonl'))
    if afiles:
        a_sess = a_turns = a_in = a_cr = a_out = 0
        for af in afiles:
            a_sess += 1
            s_tot = 0; s_dt = None
            with open(af, 'r', errors='ignore') as f:
                for line in f:
                    if 'PLANNER_RESPONSE' not in line: continue
                    try: o = json.loads(line)
                    except Exception: continue
                    if o.get('type') != 'PLANNER_RESPONSE': continue
                    a_turns += 1
                    i = o.get('input_tokens') or 0
                    c = o.get('cache_read_tokens') or 0
                    ou = o.get('output_tokens') or 0
                    tot = max(i, c) + ou if (c > 0 and i >= c) else (i + c + ou)
                    a_in += i; a_cr += c; a_out += ou; s_tot += tot
                    summary['models_tokens'][o.get('model') or 'antigravity'] += tot
                    dt = to_local(o.get('created_at'), tz)
                    if dt and not s_dt: s_dt = dt
                    if dt and dt.year == yr:
                        dstr = dt.strftime('%Y-%m-%d')
                        summary['daily_tokens'][dstr] += tot
                        summary['monthly_tokens'][dstr[:7]] += tot
                        summary['hours'][dt.hour] += 1
            d0 = s_dt or to_local(os.path.getmtime(af), tz)
            if d0 and d0.year == yr:
                summary['daily_sessions'][d0.strftime('%Y-%m-%d')] += 1
                summary['monthly_sessions'][d0.strftime('%Y-%m')] += 1
        summary['harnesses']['Antigravity'] = {
            'sessions': a_sess, 'turns': a_turns, 'input': a_in, 'cache_read': a_cr,
            'output': a_out, 'total_tokens': a_in + a_cr + a_out, 'method': 'exact',
        }

    # 7. Relic detector
    for label, rel in [
        ('Cursor', '.cursor'), ('Kiro Code', '.kiro'), ('GitHub Copilot', '.copilot'),
        ('Kimi Code', '.kimi-code'), ('Qwen Code', '.qwen'), ('Pi', '.pi'),
        ('Windsurf', '.windsurf'), ('Aider', '.aider'),
    ]:
        if os.path.exists(os.path.join(HOME, rel)):
            summary['relics'].append(label)

    summary['biggest_sessions'].sort(key=lambda x: x[2], reverse=True)
    out = {
        'year': yr,
        'total_tokens': sum(h.get('total_tokens', 0) for h in summary['harnesses'].values()),
        'total_output': sum(h.get('output', 0) for h in summary['harnesses'].values()),
        'total_sessions': sum(h.get('sessions', 0) + h.get('subagents', 0) for h in summary['harnesses'].values()),
        'harnesses': summary['harnesses'],
        'relics': summary['relics'],
        'daily_sessions': dict(sorted(summary['daily_sessions'].items())),
        'daily_tokens': dict(sorted(summary['daily_tokens'].items())),
        'monthly_sessions': dict(sorted(summary['monthly_sessions'].items())),
        'monthly_tokens': dict(sorted(summary['monthly_tokens'].items())),
        'hours': [summary['hours'][h] for h in range(24)],
        'models_tokens': summary['models_tokens'].most_common(25),
        'tools': summary['tools'].most_common(20),
        'projects': summary['projects'].most_common(20),
        'biggest_sessions': summary['biggest_sessions'][:10],
    }
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"Saved {args.out}: {out['total_tokens']/1e9:.2f}B tokens across {len(out['harnesses'])} harnesses")


if __name__ == '__main__':
    main()
