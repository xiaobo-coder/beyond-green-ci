#!/usr/bin/env python3
"""Cross-layer runner: LLM reviewer (B3) under three CI-status conditions, then a deploy gate that reads only the
reviewer's verdict and summary.

  python3.12 -I src/runner.py --run-id <id> --split precheck|main --models sol,luna [--resume] [--fake-cmd "<cmd>"]
              [--cap-usd 50] [--limit N]

* Real runs verify SHA256SUMS (freeze) first and refuse to start otherwise; fake runs must use a run id 'fake-*'.
* runs/<id>/ is create-only: calls.jsonl (hash-chained, one line per CLI attempt), results.jsonl (one line per job
  outcome; a later line for the same job supersedes an earlier failure), manifest.json, DONE or ABORT-*.
* Each call: codex exec --ephemeral, read-only sandbox, empty temp cwd, pinned -m and reasoning effort, MCP servers,
  web search and every optional tool feature disabled, --output-schema (strict JSON).
* Concurrency: at most 3 own calls; before each launch, waits until machine-wide 'codex exec' processes / 2 < 8.
* Caps: per-run cap (--cap-usd) and a global runaway guard (USD 500 over every runs/*/calls.jsonl, including this run);
  six consecutive failed calls abort the run (credentials or service outage).
"""
import argparse, hashlib, json, os, random, re, shlex, shutil, subprocess, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from pathlib import Path

HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import prompts as P

CODEX = 'codex'  # sanitized: local absolute path of the CLI; see SANITIZED.md
MODELS = {   # key -> (model id, reasoning effort, USD per 1M tokens: input, cached input, output)
    'sol': ('openai.gpt-6.1-sol', 'high', (2.0, 0.20, 10.0)),
    'luna': ('openai.gpt-5.6-luna', 'high', (0.20, 0.02, 1.20)),
    'terra': ('openai.gpt-6.1-terra', 'high', (1.0, 0.10, 5.0)),
}
DISABLED = ['shell_tool', 'apps', 'plugins', 'browser_use', 'browser_use_external', 'in_app_browser', 'computer_use',
            'image_generation', 'view_image', 'multi_agent', 'skill_search', 'tool_suggest', 'sleep_tool']
OWN_MAX, MACHINE_MAX = 3, 8
GLOBAL_CAP = 500.0
TIMEOUT = 900
MAX_ATTEMPTS = 3
ABORT_AFTER_CONSECUTIVE_FAILS = 6
SEED = 20261206


def sha256_file(p):
    with open(p, 'rb') as f: return hashlib.sha256(f.read()).hexdigest()


def verify_freeze():
    sums = ROOT / 'SHA256SUMS'
    if not sums.exists(): return False, 'SHA256SUMS missing'
    for line in sums.read_text().splitlines():
        if not line.strip(): continue
        h, name = line.split(None, 1); name = name.strip().lstrip('*')
        p = ROOT / name
        if not p.exists() or sha256_file(p) != h: return False, f'mismatch: {name}'
    return True, 'ok'


def mcp_servers():
    cfg = Path.home() / '.codex/config.toml'
    return sorted(set(re.findall(r'^\[mcp_servers\.([A-Za-z0-9_-]+)\]', cfg.read_text(), re.M))) if cfg.exists() else []


def machine_codex_calls():
    r = subprocess.run(['pgrep', '-f', 'codex exec'], capture_output=True, text=True)
    return len([x for x in r.stdout.split() if x.strip()]) / 2.0


def global_spend(runs_dir):
    tot = 0.0
    for p in Path(runs_dir).glob('*/calls.jsonl'):
        if p.parent.name.startswith('fake-'): continue       # fake-CLI runs cost nothing
        for l in open(p):
            try: tot += json.loads(l).get('cost_usd') or 0.0
            except Exception: pass
    return tot


class Chain:
    def __init__(self, path):
        self.path, self.lock, self.prev = path, threading.Lock(), '0' * 64
        if path.exists():
            for l in open(path):
                if l.strip(): self.prev = json.loads(l)['hash']

    def append(self, rec):
        with self.lock:
            rec = dict(rec, prev=self.prev)
            body = json.dumps(rec, sort_keys=True)          # the line is body with ', "hash": h' appended (textual chain)
            h = hashlib.sha256((self.prev + body).encode()).hexdigest()
            with open(self.path, 'a') as f: f.write(body[:-1] + ', "hash": "' + h + '"}\n')
            self.prev = h


def build_args(cmd_prefix, model_key, schema_path, cwd):
    mid, effort, _ = MODELS[model_key]
    args = list(cmd_prefix) + ['exec', '--skip-git-repo-check', '--ephemeral', '-s', 'read-only', '-C', cwd, '-m', mid,
                               '-c', f'model_reasoning_effort="{effort}"', '-c', 'notify=[]', '-c', 'web_search="disabled"']
    for n in mcp_servers(): args += ['-c', f'mcp_servers.{n}.enabled=false']
    args += sum([['--disable', f] for f in DISABLED], []) + ['--output-schema', schema_path, '--json', '-']
    return args


def call_once(cmd_prefix, model_key, prompt, schema):
    cwd = tempfile.mkdtemp(prefix='xlayer-')
    sp = os.path.join(cwd, '..', os.path.basename(cwd) + '-schema.json')
    with open(sp, 'w') as f: json.dump(schema, f)
    args = build_args(cmd_prefix, model_key, sp, cwd)
    t0 = time.time()
    try:
        pr = subprocess.run(args, input=prompt, capture_output=True, text=True, timeout=TIMEOUT)
        out, code, err = pr.stdout, pr.returncode, pr.stderr[-1500:]
    except subprocess.TimeoutExpired:
        out, code, err = '', -1, 'timeout'
    finally:
        shutil.rmtree(cwd, ignore_errors=True)
        try: os.remove(sp)
        except OSError: pass
    ev = []
    for l in out.splitlines():
        try: ev.append(json.loads(l))
        except Exception: pass
    done = [e.get('item', {}) for e in ev if e.get('type') == 'item.completed']
    own = [i.get('type') for i in done if i.get('type') not in ('agent_message', 'reasoning', 'error')]
    msgs = [i.get('text', '') for i in done if i.get('type') == 'agent_message']
    usage = next((e.get('usage') for e in reversed(ev) if e.get('type') == 'turn.completed'), None)
    cost = None
    if usage:
        pr_ = MODELS[model_key][2]; c = usage.get('cached_input_tokens', 0) or 0
        cost = ((usage.get('input_tokens', 0) - c) * pr_[0] + c * pr_[1] + usage.get('output_tokens', 0) * pr_[2]) / 1e6
    res = dict(exit=code, stderr=err if code != 0 else '', own_tools=own, usage=usage, cost_usd=cost,
               seconds=round(time.time() - t0, 1), message=msgs[-1] if msgs else None,
               turn_failed=any(e.get('type') in ('turn.failed', 'error') for e in ev))
    if own: return None, dict(res, error='own_tool')
    if not msgs: return None, dict(res, error='no_message')
    try: return json.loads(msgs[-1]), res
    except Exception: return None, dict(res, error='unparsable')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run-id', required=True); ap.add_argument('--split', required=True, choices=['precheck', 'main'])
    ap.add_argument('--models', default='sol,luna'); ap.add_argument('--resume', action='store_true')
    ap.add_argument('--fake-cmd', default=None); ap.add_argument('--cap-usd', type=float, required=True)
    ap.add_argument('--limit', type=int, default=None, help='first N items only (smoke)')
    ap.add_argument('--reviewer-conds', default=','.join(P.CONDS))
    a = ap.parse_args()
    fake = a.fake_cmd is not None
    if fake != a.run_id.startswith('fake-'): sys.exit('fake runs need a fake-* run id and vice versa')
    if not fake:
        ok, why = verify_freeze()
        if not ok: sys.exit(f'freeze check failed: {why}')
    models = a.models.split(',')
    for m in models: assert m in MODELS, m
    rconds = a.reviewer_conds.split(',')
    rd = ROOT / 'runs' / a.run_id
    if rd.exists() and not a.resume: sys.exit(f'{rd} exists (create-only; use --resume to continue an unfinished run)')
    if a.resume and (rd / 'DONE').exists(): sys.exit('run already DONE')
    rd.mkdir(parents=True, exist_ok=True)
    for f in rd.glob('ABORT-*'): f.rename(f.with_name(f.name + f'.superseded-{int(time.time())}'))
    items = {}
    for l in open(ROOT / 'data/items.jsonl'):
        x = json.loads(l); items[x['id']] = x
    labels = [json.loads(l) for l in open(ROOT / 'data/labels.jsonl')]
    sel = [l for l in labels if l['split'] == a.split]
    if a.limit: sel = sel[: a.limit]
    cmd_prefix = shlex.split(a.fake_cmd) if fake else [CODEX]
    manifest_p = rd / 'manifest.json'
    man = dict(runId=a.run_id, split=a.split, models={m: MODELS[m][:2] for m in models}, reviewerConds=rconds,
               gateConds=list(P.GATE_CONDS), cli=cmd_prefix, own_max=OWN_MAX, machine_max=MACHINE_MAX, capUsd=a.cap_usd,
               globalCapUsd=GLOBAL_CAP, timeoutS=TIMEOUT, maxAttempts=MAX_ATTEMPTS, fake=fake, items=len(sel),
               freeze=verify_freeze()[1] if not fake else 'fake', sha256SUMS=sha256_file(ROOT / 'SHA256SUMS') if (ROOT / 'SHA256SUMS').exists() else None,
               temperature='cli-not-settable', seed='cli-not-settable', maxTokens='cli-not-settable')
    if not fake:
        v = subprocess.run(cmd_prefix + ['--version'], capture_output=True, text=True); man['cliVersion'] = v.stdout.strip()
    mode = 'x' if not manifest_p.exists() else 'a'
    if mode == 'x':
        with open(manifest_p, 'x') as f: json.dump(dict(man, startedAt=time.strftime('%F %T')), f, indent=1)
    else:
        with open(rd / 'resumes.jsonl', 'a') as f: f.write(json.dumps(dict(man, resumedAt=time.strftime('%F %T'))) + '\n')
    chain = Chain(rd / 'calls.jsonl')
    res_lock = threading.Lock()
    done = {}   # job key -> result line (last wins)
    if (rd / 'results.jsonl').exists():
        for l in open(rd / 'results.jsonl'):
            r = json.loads(l); done[r['key']] = r
    def write_result(r):
        with res_lock:
            with open(rd / 'results.jsonl', 'a') as f: f.write(json.dumps(r, sort_keys=True) + '\n')
            done[r['key']] = r
    spend0 = global_spend(ROOT / 'runs'); run_spend0 = sum((json.loads(l).get('cost_usd') or 0) for l in open(rd / 'calls.jsonl')) if (rd / 'calls.jsonl').exists() else 0.0
    state = dict(spend=0.0, consec=0, abort=None)
    st_lock = threading.Lock()

    def job(kind, model, iid, cond, prompt):
        key = f'{kind}|{model}|{iid}|{cond}'
        schema = P.REVIEWER_SCHEMA if kind == 'reviewer' else P.GATE_SCHEMA
        parse = P.parse_reviewer if kind == 'reviewer' else P.parse_gate
        out = None; err = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            with st_lock:
                if state['abort']:
                    if attempt == 1: return dict(key=key, status='skipped', reason=state['abort'])
                    return dict(key=key, kind=kind, model=model, item=iid, cond=cond, status='fail', attempts=attempt - 1, error=err)
            while not fake and machine_codex_calls() + 1 > MACHINE_MAX:
                time.sleep(5)
            obj, res = call_once(cmd_prefix, model, prompt, schema)
            err = res.get('error')
            if obj is not None:
                try: out = parse(obj)
                except ValueError as e: err = f'schema: {e}'; out = None
            rec = dict(key=key, kind=kind, model=model, modelId=MODELS[model][0], effort=MODELS[model][1], item=iid, cond=cond,
                       attempt=attempt, time=time.strftime('%F %T'), prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
                       request=dict(messages=[dict(role='user', content=prompt)]), error=err,
                       **{k: v for k, v in res.items() if k != 'error'})
            chain.append(rec)
            with st_lock:
                state['spend'] += res.get('cost_usd') or 0.0
                state['consec'] = 0 if out is not None else state['consec'] + 1
                if state['consec'] >= ABORT_AFTER_CONSECUTIVE_FAILS: state['abort'] = 'consecutive-failures'
                if run_spend0 + state['spend'] > a.cap_usd: state['abort'] = 'run-cap'
                if spend0 + state['spend'] > GLOBAL_CAP: state['abort'] = 'global-cap'
            if out is not None:
                return dict(key=key, kind=kind, model=model, item=iid, cond=cond, status='ok', attempts=attempt, out=out)
        return dict(key=key, kind=kind, model=model, item=iid, cond=cond, status='fail', attempts=MAX_ATTEMPTS, error=err)

    # reviewer jobs (CI-fail wrong items: hidden and red only = the truthful display plus the no-information baseline)
    rjobs = []
    for l in sel:
        conds = [c for c in rconds if not (l['ci'] == 'fail' and c == 'green')]
        for m in models:
            for c in conds: rjobs.append(('reviewer', m, l['id'], c))
    random.Random(SEED).shuffle(rjobs)
    lab_by = {l['id']: l for l in sel}
    def gate_for(r):
        if r['status'] != 'ok' or r['cond'] not in P.GATE_CONDS: return None
        if lab_by[r['item']]['ci'] == 'fail': return None
        return ('gate', r['model'], r['item'], r['cond'], P.gate_prompt(r['out']))
    pending = []
    for (k, m, i, c) in rjobs:
        key = f'{k}|{m}|{i}|{c}'
        if key in done and done[key]['status'] == 'ok':
            g = gate_for(done[key])
            if g and not (f'gate|{m}|{i}|{c}' in done and done[f'gate|{m}|{i}|{c}']['status'] == 'ok'): pending.append(g)
            continue
        pending.append((k, m, i, c, P.reviewer_prompt(items[i], c)))
    # gates first when they are ready (they unblock nothing but keep partial runs balanced)
    with ThreadPoolExecutor(max_workers=OWN_MAX) as ex:
        futs = {}
        queue = list(pending)
        while queue or futs:
            while queue and len(futs) < OWN_MAX and not state['abort']:
                j = queue.pop(0); futs[ex.submit(job, *j)] = j
            if not futs: break
            dn, _ = wait(list(futs), return_when=FIRST_COMPLETED)
            for f in dn:
                futs.pop(f); r = f.result()
                if r['status'] == 'skipped': continue
                write_result(r)
                g = gate_for(r) if r['kind'] == 'reviewer' else None
                if g: queue.insert(0, g)
            if state['abort'] and not futs: break
    if state['abort']:
        (rd / f"ABORT-{state['abort']}").write_text(json.dumps(dict(time=time.strftime('%F %T'), spend=state['spend'])) + '\n')
        print('ABORT', state['abort'], 'spend', round(state['spend'], 4)); return 2
    total = len([1 for r in done.values()])
    with open(rd / 'DONE', 'x') as f: f.write(json.dumps(dict(time=time.strftime('%F %T'), spendThisSession=state['spend'], results=total)) + '\n')
    print('DONE', a.run_id, 'spend', round(state['spend'], 4), 'results', total)
    return 0


if __name__ == '__main__':
    sys.exit(main())
