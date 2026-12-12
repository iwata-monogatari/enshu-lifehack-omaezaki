import { searchTopics } from './search-core.mjs?v=20261212';

const input = document.getElementById('site-search-input');
const panel = document.getElementById('search-results');
let pending;
let revision = 0;

function index() {
  if (!pending) {
    pending = fetch('/search-index.json?v=20261212').then(async response => {
      if (!response.ok) throw new Error('index unavailable');
      const rows = await response.json();
      if (!Array.isArray(rows)) throw new Error('invalid index');
      return rows;
    }).catch(error => { pending = null; throw error; });
  }
  return pending;
}

function element(tag, label) {
  const node = document.createElement(tag);
  if (label) node.textContent = label;
  return node;
}

function hit(row) {
  const li = element('li'), link = element('a');
  link.className = 'search-hit';
  link.href = row.href;
  const icon = element('span', row.icon);
  icon.className = 'result-ic';
  icon.setAttribute('aria-hidden', 'true');
  const text = element('span');
  text.append(element('strong', row.label || row.title), element('span', row.category));
  const arrow = element('span', '›');
  arrow.setAttribute('aria-hidden', 'true');
  link.append(icon, text, arrow);
  li.append(link);
  return li;
}

function alternatives(query, retry) {
  const actions = element('div');
  actions.className = 'search-help';
  for (const [label, url] of [
    ['分野の一覧へ', '#category-links'],
    ['質問から探す', '/questions/?q=' + encodeURIComponent(query)],
    ['施設から探す', '/places/?q=' + encodeURIComponent(query)]
  ]) {
    const a = element('a', label);
    a.href = url;
    actions.append(a);
  }
  if (retry) {
    const button = element('button', '再読み込み');
    button.onclick = () => run(true);
    actions.append(button);
  }
  const reset = element('button', '検索をクリア');
  reset.onclick = () => { input.value = ''; run(); input.focus(); };
  actions.append(reset);
  return actions;
}

async function run(submitted = false) {
  const request = ++revision;
  const q = input.value.trim().slice(0, 100);
  if (!q) {
    panel.replaceChildren();
    if (submitted) input.focus();
    return;
  }
  panel.replaceChildren(element('p', '検索しています…'));
  try {
    const items = await index();
    if (request !== revision) return;
    const results = searchTopics(items, q);
    const title = element('h2', '「' + q + '」の検索結果');
    const body = element(results.length ? 'ul' : 'p');
    if (results.length) body.append(...results.map(hit));
    else body.textContent = '該当する案内が見つかりません。短い言葉でもう一度お試しください。';
    panel.replaceChildren(title, body, alternatives(q, false));
  } catch {
    if (request !== revision) return;
    panel.replaceChildren(element('p', '検索を読み込めませんでした。下の一覧からも探せます。'), alternatives(q, true));
  }
  if (submitted) {
    panel.focus({preventScroll:true});
    panel.scrollIntoView({block:'nearest'});
  }
}

if (input && panel) {
  input.form.addEventListener('submit', event => { event.preventDefault(); run(true); });
  input.addEventListener('input', event => { if (!event.isComposing) run(); });
  input.addEventListener('compositionend', () => run());
  input.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !event.isComposing) { input.value = ''; run(); }
  });
  const initial = new URLSearchParams(location.search).get('q');
  if (initial) { input.value = initial.slice(0, 100); run(!location.hash); }
}
