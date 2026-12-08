// IndexNow notifier (shared across ATAWI sites).
// Reads the LIVE sitemap, compares it with the last run's snapshot (kept in the
// Actions cache) and submits only new URLs and URLs whose <lastmod> changed.
// First run, or INDEXNOW_ALL=1, submits every URL. Does nothing until the key
// file is live, so it is safe for sites that deploy manually.
import { readFileSync, writeFileSync, mkdirSync, existsSync } from 'node:fs';

const host = process.env.INDEXNOW_HOST;
const key = process.env.INDEXNOW_KEY;
const all = process.env.INDEXNOW_ALL === '1';
const stateFile = '.indexnow-state/state.json';
if (!/^[a-z0-9.-]+$/.test(host || '') || !/^[a-zA-Z0-9-]{8,128}$/.test(key || '')) throw Error('INDEXNOW_HOST / INDEXNOW_KEY missing');
const origin = `https://${host}`;
const UA = 'atawi-indexnow/1.0 (+github actions)';
const get = async url => { const r = await fetch(url, { headers: { 'user-agent': UA }, redirect: 'follow', signal: AbortSignal.timeout(30000) }); return r.ok ? r.text() : null; };

const live = await get(`${origin}/${key}.txt`);
if (live?.trim() !== key) { console.log(`Key file not live yet at ${origin}/${key}.txt — skipped (will run after the next deploy).`); process.exit(0); }

// Collect sitemaps from robots.txt, falling back to /sitemap.xml; follow indexes.
const robots = (await get(`${origin}/robots.txt`)) || '';
const queue = [...robots.matchAll(/^\s*sitemap:\s*(\S+)/gim)].map(m => m[1]).filter(u => u.endsWith('.xml'));
if (!queue.length) queue.push(`${origin}/sitemap.xml`);
const seen = new Set(), urls = new Map();
const unescape = s => s.replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&apos;/g, "'").trim();
while (queue.length && seen.size < 200) {
  const sm = queue.shift(); if (seen.has(sm)) continue; seen.add(sm);
  const xml = await get(sm); if (!xml) { console.log(`warn: could not read ${sm}`); continue; }
  for (const m of xml.matchAll(/<sitemap>[\s\S]*?<loc>([^<]+)<\/loc>[\s\S]*?<\/sitemap>/g)) queue.push(unescape(m[1]));
  for (const m of xml.matchAll(/<url>([\s\S]*?)<\/url>/g)) {
    const loc = m[1].match(/<loc>([^<]+)<\/loc>/)?.[1]; if (!loc) continue;
    const u = unescape(loc); let h; try { h = new URL(u).host; } catch { continue; }
    if (h !== host) continue;
    urls.set(u, m[1].match(/<lastmod>([^<]+)<\/lastmod>/)?.[1]?.trim() || '');
  }
}
if (!urls.size) { console.log('No URLs found in the live sitemap — nothing to submit.'); process.exit(0); }

const prev = existsSync(stateFile) ? JSON.parse(readFileSync(stateFile, 'utf8')) : null;
const changed = (all || !prev) ? [...urls.keys()] : [...urls].filter(([u, lm]) => !(u in prev.urls) || prev.urls[u] !== lm).map(([u]) => u);
console.log(`${urls.size} URLs in sitemap; ${prev ? 'previous snapshot found' : 'first run'}; ${changed.length} to submit.`);

if (process.env.INDEXNOW_DRY === '1') { console.log('dry run:', changed.slice(0, 5)); process.exit(0); }
for (let i = 0; i < changed.length; i += 10000) {
  const urlList = changed.slice(i, i + 10000);
  const r = await fetch('https://api.indexnow.org/indexnow', {
    method: 'POST', headers: { 'content-type': 'application/json; charset=utf-8', 'user-agent': UA },
    body: JSON.stringify({ host, key, keyLocation: `${origin}/${key}.txt`, urlList }),
  });
  if (!r.ok && r.status !== 202) throw Error(`IndexNow HTTP ${r.status}: ${await r.text()}`);
  console.log(`IndexNow accepted ${urlList.length} URLs (HTTP ${r.status}).`);
}
for (const u of changed.slice(0, 20)) console.log('  ' + u);
mkdirSync('.indexnow-state', { recursive: true });
writeFileSync(stateFile, JSON.stringify({ at: new Date().toISOString(), urls: Object.fromEntries(urls) }));
