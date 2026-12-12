import assert from 'node:assert/strict';
import fs from 'node:fs';
import {renderNotices, datedAssets} from '../notice-dates.mjs';
import {searchTopics} from '../assets/search-core.mjs';

const read = path => fs.readFileSync(new URL('../' + path, import.meta.url), 'utf8');
const home = read('index.html');
const feed = read('updates/index.html');
const ledger = JSON.parse(read('data/updates.json'));
const categories = JSON.parse(read('data/categories.json')).categories;
const site = 'https://omaezaki.enshu-lifehack.com';
const search = JSON.parse(read('search-index.json'));
const pages = new Set([...read('sitemap.xml').matchAll(/<loc>(.+?)<\/loc>/g)].map(match => new URL(match[1]).pathname));

assert.equal(categories.length, 13);
for (const cat of categories) {
  for (const item of cat.items) {
    const path = new URL(item.url).pathname;
    assert.ok(pages.has(path));
    assert.ok(home.includes('href="' + path + '">' + item.label + '</a>'), item.label);
  }
}
assert.match(home, /href="\/life\/play-out\/visit-library\/"><span aria-hidden="true">📚<\/span>図書館アスパルの開館日/);
assert.doesNotMatch(home, /href="\/discover\/tea-and-farm-products\/">[^<]*図書館/);
assert.ok(!searchTopics(search,'実家を売りたい').some(x => x.href.includes('/farmland/')));
for (const item of search) {
  const {pathname, hash} = new URL(item.href,site);
  assert.ok(pages.has(pathname), item.href);
  if (hash) assert.ok(read(pathname.slice(1)+'index.html').includes('id="'+hash.slice(1)+'"'));
}

const old = '<article class="update-card" data-update-end="2026-12-28"><h2><a href="/">案内</a></h2></article>';
const wrap = old+'<div class="update-list" id="past-update-list"></div>';
assert.equal(renderNotices(wrap, '2026-12-28'), wrap);
const moved = renderNotices(wrap, '2026-12-29');
assert.ok(moved.indexOf('past-update-list') < moved.indexOf(old));
assert.equal(renderNotices(moved,'2026-12-30'),moved);
assert.equal(renderNotices('<a class="browse-card" data-update-end="2026-12-28" href="/">期限</a>','2026-12-29'),'');
const future = renderNotices(feed, '2099-01-01');
assert.equal((future.match(/class="update-card"/g)||[]).length, ledger.length);
assert.ok(!future.split('id="past-updates"')[0].includes('data-update-end='));
assert.ok(!renderNotices(home,'2099-01-01').includes('data-update-end='));
for (const path of ['/', '/updates/', '/guide/']) {
  const raw = read(path.slice(1)+'index.html');
  const response = await datedAssets(new Request(site+path), {ASSETS:{fetch:async () => new Response(raw,{headers:{'Content-Type':'text/html'}})}});
  const page = await response.text();
  assert.ok(page.includes('id="main-content"'));
  if (path === '/guide/') assert.equal(raw, page);
}
console.log('Portal navigation, search targets and expiry checks passed.');
