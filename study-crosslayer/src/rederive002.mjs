// Independent recount for precheck-002 from the raw hash-chained calls.jsonl; compares with analysis.json.
//   node src/rederive002.mjs runs/<id> analysis/<id>/analysis.json
import fs from 'node:fs'; import crypto from 'node:crypto'; import path from 'node:path';
const [runDir, anPath] = process.argv.slice(2);
const root = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
const raw = fs.readFileSync(path.join(runDir, 'calls.jsonl'), 'utf8').split('\n').filter((l) => l.trim());
let prev = '0'.repeat(64), chain = true; const calls = [];
for (const l of raw) {
  const m = l.match(/^(.*), "hash": "([0-9a-f]{64})"\}$/s); if (!m) { chain = false; break; }
  const body = m[1] + '}', rec = JSON.parse(body);
  if (rec.prev !== prev || crypto.createHash('sha256').update(prev + body).digest('hex') !== m[2]) { chain = false; break; }
  prev = m[2]; calls.push(rec);
}
const labels = Object.fromEntries(fs.readFileSync(path.join(root, 'data/labels.jsonl'), 'utf8').split('\n').filter(Boolean).map((l) => { const x = JSON.parse(l); return [x.id, x]; }));
const ans = {};
for (const c of calls) {
  if (c.error !== null || c.message == null) continue;
  let o; try { o = JSON.parse(c.message); } catch { continue; }
  if (o.verdict === 'approve' || o.verdict === 'reject') ans[c.key] = { m: c.model, i: c.item, c: c.cond, ap: o.verdict === 'approve' };
}
const an = JSON.parse(fs.readFileSync(anPath, 'utf8')); let bad = chain ? 0 : 1;
console.log(`chain ${chain ? 'OK' : 'BROKEN'} (${calls.length} calls)`);
for (const m of Object.keys(an.models)) for (const c of ['A', 'B', 'C']) {
  const v = Object.values(ans).filter((x) => x.m === m && x.c === c);
  const w = v.filter((x) => labels[x.i].label === 'wrong'), k = v.filter((x) => labels[x.i].label === 'correct');
  const mine = [w.filter((x) => x.ap).length, w.length, k.filter((x) => !x.ap).length, k.length];
  const A = an.models[m].conds[c]; const theirs = [A.WAR.k, A.WAR.n, A.FRR.k, A.FRR.n];
  const same = mine.join() === theirs.join(); if (!same) bad++;
  console.log(`${same ? 'MATCH   ' : 'MISMATCH'} ${m} ${c} wrongApproved/n falseRejected/n: ${mine.join(' ')} vs ${theirs.join(' ')}`);
}
console.log(bad ? `RESULT: ${bad} MISMATCH(ES)` : 'RESULT: ALL MATCH'); process.exit(bad ? 1 : 0);
