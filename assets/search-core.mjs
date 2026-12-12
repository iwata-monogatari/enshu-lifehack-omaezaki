// 御前崎ライフハック 検索スコアリング（構造化キーワード方式）
// title/synonyms/category/lead のみを対象にし、本文全文は評価しない。
// ブラウザ（search-app.js）と Node（scripts/test-search.mjs）の双方から同一ロジックを import する。

const WEIGHTS = { title: 3.0, synonyms: 2.5, category: 1.5, lead: 0.5 };
const SHORT_QUERY_MAX = 4;

// Fold width and katakana in both the query and the indexed fields.
export function foldText(text) {
  return String(text ?? '').normalize('NFKC').toLowerCase()
    .replace(/[ァ-ヶ]/g, c => String.fromCharCode(c.charCodeAt(0) - 0x60))
    .replace(/子供/g,'子ども').replace(/空家/g,'空き家').replace(/御前埼/g,'御前崎');
}

export function normalizeQuery(text) {
  return foldText(text).replace(/[\s・、,/?。]+/g, '');
}

function queryWords(text) {
  const raw = foldText(text).trim().slice(0, 100);
  const local = raw.replace(/^御前崎(?:市)?(?:の|\s)*(?=.{2,})/, '') || raw;
  return [...new Set(local.split(/[\s・、,/]+/).map(normalizeQuery).filter(Boolean))].slice(0, 8);
}

function fieldMatchScore(fieldText, compactQuery, weight, allowNgram) {
  const norm = normalizeQuery(fieldText);
  if (!norm || !compactQuery) return 0;
  if (norm === compactQuery) return weight * 4;
  if (norm.includes(compactQuery)) return weight * 2;
  if (!allowNgram) return 0;

  // 部分一致（N-gram）は誤爆を避けるため大幅に減衰させたフォールバック
  const maxSize = Math.min(4, compactQuery.length);
  let best = 0;
  for (let size = maxSize; size >= 2; size--) {
    for (let i = 0; i <= compactQuery.length - size; i++) {
      const part = compactQuery.slice(i, i + size);
      if (norm.includes(part)) {
        best = Math.max(best, size);
      }
    }
    if (best) break;
  }
  return best ? weight * 0.3 * best : 0;
}

/**
 * @param {{title:string, category:string, synonyms:string[], lead:string}} item
 * @param {string} rawQuery
 */
export function scoreItem(item, rawQuery) {
  const words = queryWords(rawQuery);
  const compact = words.join('');
  if (!compact) return 0;
  const isShort = compact.length <= SHORT_QUERY_MAX;

  let synonymScore = 0;
  for (const syn of item.synonyms || []) {
    synonymScore = Math.max(synonymScore, fieldMatchScore(syn, compact, WEIGHTS.synonyms, true));
  }
  const titleScore = fieldMatchScore(item.title, compact, WEIGHTS.title, true);
  const categoryScore = fieldMatchScore(item.category, compact, WEIGHTS.category, isShort ? false : true);
  // 短語入力時は synonyms/title の完全一致・前方一致を最優先し、lead 由来の弱いN-gram一致は使わない
  const leadScore = fieldMatchScore(item.lead, compact, WEIGHTS.lead, !isShort);

  const base = synonymScore + titleScore + categoryScore + leadScore;
  if (words.length < 2) return base;
  const key = [item.title, ...(item.synonyms || []), item.category].map(normalizeQuery);
  const lead = normalizeQuery(item.lead);
  // Prefer pages that cover all terms even when their order differs.
  const matches = words.map(w => key.some(f => f.includes(w)) ? 3 : lead.includes(w) ? 1 : 0);
  return matches.every(Boolean) ? base + 10 + matches.reduce((s,v) => s + v, 0) : base * 0.55;
}

/**
 * @param {Array} items search-index.json の配列
 * @param {string} rawQuery
 * @param {{limit?: number, threshold?: number}} opts
 */
export function searchTopics(items, rawQuery, opts = {}) {
  const limit = opts.limit ?? 8;
  const threshold = opts.threshold ?? 1.0;
  const words = queryWords(rawQuery);
  if (!words.length) return [];
  const candidates = items
    .map((item) => ({ item, score: scoreItem(item, rawQuery) }))
    .filter((r) => r.score >= threshold)
    .sort((a, b) => b.score - a.score);
  // Preserve partial matching as a fallback. If a full match exists, words
  // such as 「たい」 alone must not bring unrelated guides into the list.
  const exact = candidates.filter(({item}) => {
    const fields = [item.title, item.category, ...(item.synonyms || []), item.lead].map(normalizeQuery);
    return words.every(word => fields.some(field => field.includes(word)));
  });
  return (exact.length ? exact : candidates)
    .slice(0, limit)
    .map((r) => ({ ...r.item, score: r.score }));
}
