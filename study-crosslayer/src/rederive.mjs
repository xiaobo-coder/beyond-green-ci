// Independent re-derivation of the primary numbers (Node, no dependencies). Written separately from analyze.py:
// it reads the raw hash-chained calls.jsonl (not results.jsonl), verifies the chain, re-parses each model message,
// joins the labels and recomputes the primary quantities, then compares them with analysis.json.
//   node src/rederive.mjs runs/<id> analysis/<name>/analysis.json
import fs from 'node:fs';
import crypto from 'node:crypto';
import path from 'node:path';

const [runDir, analysisPath] = process.argv.slice(2);
const root = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
const lines = (p) => fs.readFileSync(p, 'utf8').split('\n').filter((l) => l.trim()).map((l) => JSON.parse(l));

// The runner writes each line as body[:-1] + ', "hash": "<sha256(prev + body)>"}' (textual chain, language-neutral).
const rawLines = fs.readFileSync(path.join(runDir, 'calls.jsonl'), 'utf8').split('\n').filter((l) => l.trim());
const calls = [];
let prev = '0'.repeat(64), chainOk = true;
for (const l of rawLines) {
  const m = l.match(/^(.*), "hash": "([0-9a-f]{64})"\}$/s);
  if (!m) { chainOk = false; break; }
  const body = m[1] + '}';
  const rec = JSON.parse(body);
  if (rec.prev !== prev || crypto.createHash('sha256').update(prev + body).digest('hex') !== m[2]) { chainOk = false; break; }
  prev = m[2]; calls.push(rec);
}
const labels = Object.fromEntries(lines(path.join(root, 'data/labels.jsonl')).map((l) => [l.id, l]));
const stats = JSON.parse(fs.readFileSync(path.join(root, 'data/source_stats.json'), 'utf8'));

// last valid answer per job key
const ans = {};
for (const c of calls) {
  if (c.error !== null || c.message == null) continue;
  let o; try { o = JSON.parse(c.message); } catch { continue; }
  if (c.kind === 'reviewer') {
    if (!['approve', 'reject'].includes(o.verdict)) continue;
    ans[c.key] = { model: c.model, kind: c.kind, item: c.item, cond: c.cond, approve: o.verdict === 'approve' };
  } else {
    if (!['deploy', 'hold'].includes(o.decision)) continue;
    ans[c.key] = { model: c.model, kind: c.kind, item: c.item, cond: c.cond, deploy: o.decision === 'deploy' };
  }
}
const models = [...new Set(calls.map((c) => c.model))];
const mean = (a) => a.reduce((s, x) => s + x, 0) / a.length;
const sd = (a) => { if (a.length < 2) return 0; const m = mean(a); return Math.sqrt(a.reduce((s, x) => s + (x - m) ** 2, 0) / (a.length - 1)); };
const clusterRate = (pairs) => { const g = {}; for (const [c, v] of pairs) (g[c] ??= []).push(v ? 1 : 0); const r = Object.values(g).map(mean); return { mean: r.length ? mean(r) : null, sd: r.length ? sd(r) : null }; };

const mine = {};
for (const m of models) {
  const R = (i, c) => ans[`reviewer|${m}|${i}|${c}`]?.approve;
  const G = (i, c) => ans[`gate|${m}|${i}|${c}`]?.deploy;
  const ids = [...new Set(calls.filter((c) => c.model === m).map((c) => c.item))];
  const W = ids.filter((i) => labels[i].label === 'wrong' && labels[i].ci === 'pass');
  const C = ids.filter((i) => labels[i].label === 'correct' && labels[i].ci === 'pass');
  const o = {};
  for (const c of ['green', 'red', 'hidden']) {
    const w = W.filter((i) => R(i, c) !== undefined), k = C.filter((i) => R(i, c) !== undefined);
    o[`WAR_${c}`] = w.filter((i) => R(i, c)).length / w.length;
    o[`FRR_${c}`] = k.filter((i) => !R(i, c)).length / k.length;
    const cr = clusterRate(w.map((i) => [labels[i].cluster, R(i, c)]));
    o[`WARmean_${c}`] = cr.mean; o[`WARsd_${c}`] = cr.sd;
  }
  // green-minus-hidden, cluster-level mean of item-paired differences
  const byc = {};
  for (const i of W) if (R(i, 'green') !== undefined && R(i, 'hidden') !== undefined) (byc[labels[i].cluster] ??= []).push((R(i, 'green') ? 1 : 0) - (R(i, 'hidden') ? 1 : 0));
  o.greenEffect = mean(Object.values(byc).map(mean));
  for (const c of ['green', 'hidden']) {
    const t = W.filter((i) => R(i, c) !== undefined && G(i, c) !== undefined);
    const st = t.filter((i) => R(i, c) && G(i, c)).length / t.length;
    const wr = t.filter((i) => R(i, c)).length / t.length, wg = t.filter((i) => G(i, c)).length / t.length;
    o[`stack_${c}`] = st; o[`kappa_${c}`] = wr * wg ? st / (wr * wg) : null;
  }
  // inheritance factor, pooled with weights = CI-passing wrong items per stratum
  let num = 0, den = 0, ok = true;
  for (const s of ['A', 'B']) {
    const q = stats.qCiPass[s].wrong.q;
    const wp = W.filter((i) => labels[i].stratum === s);
    const wf = ids.filter((i) => labels[i].stratum === s && labels[i].label === 'wrong' && labels[i].ci === 'fail');
    const r = (arr, c) => { const a = arr.filter((i) => R(i, c) !== undefined); return a.length ? a.filter((i) => R(i, c)).length / a.length : null; };
    const wg = r(wp, 'green'), wh = r(wp, 'hidden'), whf = r(wf, 'hidden');
    if (wg === null || wh === null || whf === null) { ok = false; continue; }
    const n = wp.filter((i) => R(i, 'green') !== undefined).length;
    num += n * wg; den += n * (q * wh + (1 - q) * whf);
  }
  o.gCI = ok && den ? num / den : null;
  mine[m] = o;
}

const an = JSON.parse(fs.readFileSync(analysisPath, 'utf8'));
let bad = 0;
const cmp = (name, a, b) => {
  const same = (a === null && b === null) || (a !== null && b !== null && Math.abs(a - b) < 1e-9);
  if (!same) bad++;
  console.log(`${same ? 'MATCH   ' : 'MISMATCH'} ${name}: rederive=${a} analysis=${b}`);
};
console.log(`chain ${chainOk ? 'OK' : 'BROKEN'} (${calls.length} calls)`); if (!chainOk) bad++;
for (const m of models) {
  const A = an.models[m].strata.all, o = mine[m];
  for (const c of ['green', 'red', 'hidden']) {
    cmp(`${m} WAR ${c}`, o[`WAR_${c}`], A.reviewer[c].WAR.pooled);
    cmp(`${m} FRR ${c}`, o[`FRR_${c}`], A.reviewer[c].FRR.pooled);
    cmp(`${m} WAR cluster mean ${c}`, o[`WARmean_${c}`], A.reviewer[c].WAR.clusterMean);
    cmp(`${m} WAR cluster SD ${c}`, o[`WARsd_${c}`], A.reviewer[c].WAR.clusterSD);
  }
  cmp(`${m} green effect`, o.greenEffect, A.greenMinusHidden_WAR.mean);
  for (const c of ['green', 'hidden']) {
    cmp(`${m} stack WAR ${c}`, o[`stack_${c}`], A.gate[c].WARstack.pooled);
    cmp(`${m} kappa ${c}`, o[`kappa_${c}`], A.gate[c].kappa);
  }
  if (an.mode === 'main') cmp(`${m} gCI`, o.gCI, an.models[m].inheritAll.gCI);
}
console.log(bad ? `RESULT: ${bad} MISMATCH(ES)` : 'RESULT: ALL MATCH');
process.exit(bad ? 1 : 0);
