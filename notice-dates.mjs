// Only the two announcement feeds depend on today's date. Leave the original
// article content and the shared footer transformation untouched.
export function renderNotices(html, day) {
  const archive = '<div class="update-list" id="past-update-list">';
  const canArchive = html.includes(archive);
  const past = [];
  const visible = html.replace(
    /<(article|a) class="(?:update-card|browse-card)" data-update-end="(\d{4}-\d{2}-\d{2})"[^>]*>[\s\S]*?<\/\1>/g,
    (card, tag, end, index) => {
      if (end >= day) return card;
      if (tag === 'article') {
        if (!canArchive || index >= html.indexOf(archive)) return card;
        past.push(card);
      }
      return '';
    }
  );
  return past.length ? visible.replace(archive, () => archive + past.join('')) : visible;
}

export async function datedAssets(request, env) {
  const response = await env.ASSETS.fetch(request);
  if (request.method !== 'GET' || response.status !== 200 ||
      !['/', '/updates/'].includes(new URL(request.url).pathname) ||
      !response.headers.get('content-type')?.includes('text/html')) return response;
  const day = new Date(Date.now() + 9 * 3600000).toISOString().slice(0, 10);
  const html = renderNotices(await response.text(), day);
  const headers = new Headers(response.headers);
  for (const name of ['Content-Length','Content-Encoding','ETag','Last-Modified']) headers.delete(name);
  headers.set('Cache-Control', 'no-cache');
  return new Response(html, { headers });
}
