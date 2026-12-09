#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI検索向けの整備ツール（標準ライブラリのみ）。

静的HTMLを読み、ページに実際に書かれている内容だけから次を作る。
  jsonld : 各ページに構造化データ(JSON-LD)を埋め込む
           WebPage / BreadcrumbList / FAQPage、トップは WebSite / Organization
  llms   : llms.txt（サイトの案内図）を作る
  robots : robots.txt に AI検索クローラーの許可を明記する
  all    : 上の3つをまとめて実行

使い方:  python scripts/aiseo.py all        （設定は同じフォルダの aiseo.json）
         python scripts/aiseo.py jsonld --check   （書き込まずに件数だけ表示）

何度実行しても同じ結果になる。埋め込みは <!-- AISEO:START --> と
<!-- AISEO:END --> の間だけを書き換え、ほかの部分には触れない。
ページを作り直したあとは、もう一度このツールを実行する。
"""
import html
import json
import os
import re
import sys

START, END = "<!-- AISEO:START -->", "<!-- AISEO:END -->"
HERE = os.path.dirname(os.path.abspath(__file__))

# AI検索（回答に引用するための巡回・利用者の質問に答えるための取得）用のクローラー。
# 学習用クローラー（GPTBot・ClaudeBot など）はここに含めない。
AI_SEARCH_BOTS = [
    ("OAI-SearchBot", "ChatGPTの検索"),
    ("ChatGPT-User", "ChatGPTが利用者の質問に答えるための取得"),
    ("PerplexityBot", "Perplexityの検索"),
    ("Perplexity-User", "Perplexityが利用者の質問に答えるための取得"),
    ("Claude-SearchBot", "Claudeの検索"),
    ("Claude-User", "Claudeが利用者の質問に答えるための取得"),
]

DEFAULT_EXCLUDE = [".git", ".github", ".wrangler", "node_modules", "parts", "reports", "docs",
                   "_staging", "scripts", "data", "__pycache__", "templates", "tools", "tests",
                   "functions", "migrations", "source-materials", "work-records", "logs"]


def load_config(path=None):
    path = path or os.path.join(HERE, "aiseo.json")
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    base_dir = os.path.dirname(os.path.abspath(path))
    cfg["root"] = os.path.normpath(os.path.join(base_dir, cfg.get("root", "..")))
    cfg["base"] = cfg["base"].rstrip("/")
    cfg.setdefault("exclude", DEFAULT_EXCLUDE)
    cfg.setdefault("exclude_files", ["404.html"])
    cfg.setdefault("clean_urls", "dir")  # dir: /a/index.html -> /a/ ; html: keep .html ; strip: /a.html -> /a
    return cfg


def text_of(fragment):
    fragment = re.sub(r"<(script|style)\b.*?</\1>", " ", fragment, flags=re.S | re.I)
    fragment = re.sub(r"<br\s*/?>|</p>|</li>|</div>|</h[1-6]>", " ", fragment, flags=re.I)
    fragment = re.sub(r"<[^>]+>", "", fragment)
    return re.sub(r"\s+", " ", html.unescape(fragment)).strip()


def attr(tag, name):
    m = re.search(r'\b%s\s*=\s*("([^"]*)"|\'([^\']*)\')' % re.escape(name), tag, re.I)
    return html.unescape(m.group(2) if m.group(2) is not None else m.group(3)) if m else None


def meta(doc, name):
    for m in re.finditer(r"<meta\b[^>]*>", doc, re.I):
        tag = m.group(0)
        if (attr(tag, "name") or attr(tag, "property") or "").lower() == name:
            return (attr(tag, "content") or "").strip()
    return ""


def iter_pages(cfg):
    root = cfg["root"]
    excl = set(cfg["exclude"])
    for d, dirs, files in os.walk(root):
        rel = os.path.relpath(d, root).replace("\\", "/")
        dirs[:] = sorted(x for x in dirs if not x.startswith(".") and
                         (x if rel == "." else rel + "/" + x) not in excl and x not in excl)
        for f in sorted(files):
            if not f.endswith(".html"):
                continue
            p = f if rel == "." else rel + "/" + f
            if p in cfg["exclude_files"] or f in cfg["exclude_files"]:
                continue
            yield p


def url_for(cfg, rel):
    if rel.endswith("index.html"):
        return cfg["base"] + "/" + rel[:-len("index.html")]
    if cfg["clean_urls"] == "strip":
        return cfg["base"] + "/" + rel[:-len(".html")]
    return cfg["base"] + "/" + rel


def read_page(cfg, rel):
    """ページを読み、検索に出すページなら情報を返す。出さないページは None。"""
    with open(os.path.join(cfg["root"], rel), encoding="utf-8", newline="") as f:
        doc = f.read()
    head = doc[: doc.lower().find("</head>")] if "</head>" in doc.lower() else ""
    if not head:
        return None
    m = re.search(r"<title[^>]*>(.*?)</title>", head, re.S | re.I)
    if not m or not text_of(m.group(1)):
        return None
    if re.search(r"<meta\b[^>]*http-equiv\s*=\s*[\"']?refresh", head, re.I):
        return None
    if "noindex" in (meta(head, "robots") or "").lower():
        return None
    url = url_for(cfg, rel)
    canon = None
    for lm in re.finditer(r"<link\b[^>]*>", head, re.I):
        if (attr(lm.group(0), "rel") or "").lower() == "canonical":
            canon = attr(lm.group(0), "href")
    if canon:
        if canon.startswith("/"):
            canon = cfg["base"] + canon
        if canon.rstrip("/") != url.rstrip("/") and canon.rstrip("/") + ".html" != url:
            return None  # 正規URLが別のページ＝重複ページなので対象外
        url = canon
    return {"rel": rel, "doc": doc, "head": head, "url": url,
            "title": text_of(m.group(1)), "description": meta(head, "description"),
            "is_home": rel == "index.html"}


def short_title(cfg, title):
    """題名の末尾に付いたサイト名の部分を外す。"""
    names = [cfg["site_name"]] + cfg.get("title_suffixes", [])
    parts = re.split(r"\s*[|｜]\s*|\s+[-–—]\s+", title)
    while len(parts) > 1 and any(n in parts[-1] for n in names):
        parts.pop()
    if len(parts) > 1 and any(parts[0].strip() == n for n in names):
        parts.pop(0)
    out = "｜".join(x.strip() for x in parts if x.strip())
    return out or title


def find_breadcrumb(cfg, page):
    doc = page["doc"]
    m = re.search(r"<(p|nav|ol|ul|div)\b[^>]*class\s*=\s*[\"'][^\"']*breadcrumb[^\"']*[\"'][^>]*>(.*?)</\1>", doc, re.S | re.I)
    if not m:
        return None
    body = m.group(2)
    items, last = [], 0
    for a in re.finditer(r"<a\b([^>]*)>(.*?)</a>", body, re.S | re.I):
        href, name = attr(a.group(1), "href"), text_of(a.group(2))
        last = a.end()
        if not href or not name:
            continue
        if href.startswith("/"):
            href = cfg["base"] + href
        elif not href.startswith("http"):
            continue
        items.append((name, href))
    tail = re.sub(r"^[\s／/›>»→・|｜]+", "", text_of(body[last:])).strip()
    if tail:
        items.append((tail, page["url"]))
    if len(items) < 2:
        return None
    return {"@type": "BreadcrumbList", "@id": page["url"] + "#breadcrumb",
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": u}
                                for i, (n, u) in enumerate(items)]}


def find_faq(cfg, page):
    doc = page["doc"]
    pat = cfg.get("faq_container", r"class\s*=\s*[\"'](?:[^\"']*\s)?(?:qa|faq|faq-list|qa-list)(?:\s[^\"']*)?[\"']")
    qas, seen = [], set()
    for c in re.finditer(pat, doc, re.I):
        nxt = re.search(r"<h2\b|</main>|</body>", doc[c.end():], re.I)
        seg = doc[c.end(): c.end() + nxt.start()] if nxt else doc[c.end():]
        for d in re.finditer(r"<details\b[^>]*>\s*<summary\b[^>]*>(.*?)</summary>(.*?)</details>", seg, re.S | re.I):
            q, a = text_of(d.group(1)), text_of(d.group(2))
            if q and a and q not in seen:
                seen.add(q)
                qas.append({"@type": "Question", "name": q,
                            "acceptedAnswer": {"@type": "Answer", "text": a}})
    if len(qas) < 2:
        return None
    return {"@type": "FAQPage", "@id": page["url"] + "#faq", "mainEntity": qas}


def find_date(cfg, page):
    pat = cfg.get("date_pattern", r"(?:最終確認日|最終更新日|更新日|最終更新)\s*[：:]\s*(\d{4})\s*[/年.\-]\s*(\d{1,2})\s*[/月.\-]\s*(\d{1,2})")
    m = re.search(pat, text_of(page["doc"][page["doc"].lower().find("<body"):]))
    if not m:
        return None
    y, mo, d = (int(x) for x in m.groups())
    if not (2000 <= y <= 2100 and 1 <= mo <= 12 and 1 <= d <= 31):
        return None
    return "%04d-%02d-%02d" % (y, mo, d)


def existing_types(doc):
    stripped = re.sub(re.escape(START) + r".*?" + re.escape(END), "", doc, flags=re.S)
    types = set()
    for s in re.finditer(r"<script\b[^>]*application/ld\+json[^>]*>(.*?)</script>", stripped, re.S | re.I):
        types.update(re.findall(r'"@type"\s*:\s*"([A-Za-z]+)"', s.group(1)))
        for arr in re.findall(r'"@type"\s*:\s*\[([^\]]*)\]', s.group(1)):
            types.update(re.findall(r'"([A-Za-z]+)"', arr))
    return types


PAGE_TYPES = {"WebPage", "Article", "BlogPosting", "NewsArticle", "CollectionPage", "AboutPage",
              "ContactPage", "ItemPage", "ProfilePage", "QAPage", "ScholarlyArticle", "LearningResource",
              "MusicRecording", "VideoObject", "ImageObject"}


def build_graph(cfg, page):
    have = existing_types(page["doc"])
    base = cfg["base"]
    pub = cfg.get("publisher")
    graph = []
    site_id, org_id = base + "/#website", base + "/#organization"
    if page["is_home"]:
        if "WebSite" not in have:
            site = {"@type": "WebSite", "@id": site_id, "url": base + "/", "name": cfg["site_name"],
                    "inLanguage": cfg.get("lang", "ja")}
            desc = cfg.get("description") or page["description"]
            if desc:
                site["description"] = desc
            if cfg.get("alternate_name"):
                site["alternateName"] = cfg["alternate_name"]
            if pub:
                site["publisher"] = {"@id": org_id}
            graph.append(site)
        if pub and not ({"Organization", "LocalBusiness", "RealEstateAgent"} & have):
            org = {"@type": "Organization", "@id": org_id}
            org.update(pub)
            graph.append(org)
    if not (PAGE_TYPES & have):
        node = {"@type": cfg.get("page_type", "WebPage"), "@id": page["url"] + "#webpage", "url": page["url"],
                "name": short_title(cfg, page["title"]) or page["title"],
                "inLanguage": cfg.get("lang", "ja"),
                "isPartOf": {"@id": site_id} if page["is_home"] else
                {"@type": "WebSite", "@id": site_id, "url": base + "/", "name": cfg["site_name"]}}
        if page["description"]:
            node["description"] = page["description"]
        date = find_date(cfg, page)
        if date:
            node["dateModified"] = date
        if pub and not page["is_home"]:
            node["publisher"] = dict({"@type": "Organization", "@id": org_id}, **{k: v for k, v in pub.items() if k in ("name", "url")})
        graph.append(node)
    else:
        node = None
    if "BreadcrumbList" not in have:
        bc = find_breadcrumb(cfg, page)
        if bc:
            graph.append(bc)
            if node:
                node["breadcrumb"] = {"@id": bc["@id"]}
    if "FAQPage" not in have and cfg.get("faq", True):
        faq = find_faq(cfg, page)
        if faq:
            graph.append(faq)
    return graph


def render(graph):
    data = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False, separators=(",", ":"))
    data = data.replace("</", "<\\/").replace("<!--", "<\\!--")
    return START + '<script type="application/ld+json">' + data + "</script>" + END


def cmd_jsonld(cfg, check=False):
    changed = pages = faq = bc = skipped = 0
    for rel in iter_pages(cfg):
        page = read_page(cfg, rel)
        if page is None:
            skipped += 1
            continue
        pages += 1
        graph = build_graph(cfg, page)
        doc = page["doc"]
        block_re = re.compile(r"[ \t]*" + re.escape(START) + r".*?" + re.escape(END) + r"\r?\n?", re.S)
        clean = block_re.sub("", doc)
        if graph:
            faq += any(n["@type"] == "FAQPage" for n in graph)
            bc += any(n["@type"] == "BreadcrumbList" for n in graph)
            idx = clean.lower().find("</head>")
            nl = "\r\n" if "\r\n" in clean else "\n"
            new = clean[:idx] + render(graph) + nl + clean[idx:]
        else:
            new = clean
        if new != doc:
            changed += 1
            if not check:
                with open(os.path.join(cfg["root"], rel), "w", encoding="utf-8", newline="") as f:
                    f.write(new)
    print("jsonld: 対象%d 変更%d (FAQ %d / パンくず %d) 対象外%d%s" % (pages, changed, faq, bc, skipped, " [check]" if check else ""))
    return changed


def cmd_llms(cfg, check=False):
    per_section = cfg.get("llms_per_section", 60)
    total_cap = cfg.get("llms_max", 400)
    pages = [p for p in (read_page(cfg, r) for r in iter_pages(cfg)) if p]
    home = next((p for p in pages if p["is_home"]), None)
    desc = cfg.get("description") or (home["description"] if home else "")
    out = ["# " + cfg["site_name"], ""]
    if desc:
        out += ["> " + desc, ""]
    for line in cfg.get("llms_notes", []):
        out.append(line)
    if cfg.get("llms_notes"):
        out.append("")
    pub = cfg.get("publisher")
    if pub:
        out += ["運営: %s%s" % (pub.get("name", ""), "（%s）" % pub["url"] if pub.get("url") else ""), ""]
    out += ["- サイト: %s/" % cfg["base"], "- 全ページ一覧: %s" % cfg.get("sitemap", cfg["base"] + "/sitemap.xml"), ""]
    top = {}
    for p in pages:
        if p["is_home"]:
            continue
        seg = p["rel"].split("/")[0] if "/" in p["rel"] else ""
        top.setdefault(seg, []).append(p)
    # ページ数の多い区分は、ひとつ下の階層で分けて載せる
    sections = {}
    for seg, items in top.items():
        if seg and len(items) > per_section:
            sub = {}
            for p in items:
                parts = p["rel"].split("/")
                sub.setdefault(parts[1] if len(parts) > 2 else "", []).append(p)
            for k, v in sub.items():
                # 2ページ以上ある下位区分だけを独立させ、残りは親の区分に置く
                key = seg + "/" + k if k and len(v) > 1 else seg
                sections.setdefault(key, []).extend(v)
        else:
            sections[seg] = items
    labels = cfg.get("llms_sections", {})
    # 1ページしかない区分は「主なページ」にまとめる
    singles = [k for k, v in sections.items() if len(v) == 1 and k not in labels]
    main_pages = [sections.pop(k)[0] for k in sorted(singles)]
    main_pages += sections.pop("", [])
    # どのページにも同じ説明文が入っている場合は、説明文を載せない
    seen_desc = {}
    for p in pages:
        seen_desc[p["description"]] = seen_desc.get(p["description"], 0) + 1

    def entry(p):
        line = "- [%s](%s)" % (short_title(cfg, p["title"]).replace("[", "(").replace("]", ")"), p["url"])
        if p["description"] and seen_desc[p["description"]] == 1 and p["description"] != desc:
            line += ": " + p["description"]
        return line

    count = 0
    if main_pages:
        out += ["## 主なページ", ""]
        for p in sorted(main_pages, key=lambda p: p["rel"])[: per_section * 2]:
            out.append(entry(p))
            count += 1
        out.append("")
    order = [s for s in labels if s in sections] + sorted(s for s in sections if s not in labels)
    for seg in order:
        items = sorted(sections[seg], key=lambda p: (p["rel"].count("/"), p["rel"]))
        index = next((p for p in items if p["rel"] == seg + "/index.html"), None)
        label = labels.get(seg) or (short_title(cfg, index["title"]).split("｜")[0] if index else seg)
        out += ["## " + label, ""]
        shown = items[:per_section]
        for p in shown:
            if count >= total_cap:
                break
            count += 1
            out.append(entry(p))
        if len(items) > len(shown):
            out.append("- ほか%dページ（全ページ一覧を参照）" % (len(items) - len(shown)))
        out.append("")
    text = "\n".join(out).rstrip() + "\n"
    target = os.path.join(cfg["root"], "llms.txt")
    old = open(target, encoding="utf-8").read() if os.path.exists(target) else None
    if old is not None and "llms_overwrite" not in cfg and not old.startswith("# " + cfg["site_name"]):
        print("llms: 既存の llms.txt があるため変更しません")
        return 0
    if text != old and not check:
        with open(target, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    print("llms: %dページを掲載%s" % (count, "（変更なし）" if text == old else ""))
    return int(text != old)


def patch_robots(text, sitemap=None):
    """robots.txt の文字列に AI検索クローラーの許可グループを足して返す。"""
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.replace("\r\n", "\n").split("\n")
    groups, cur, in_rules = {}, None, False
    for ln in lines:
        s = ln.split("#", 1)[0].strip()
        m = re.match(r"(?i)user-agent\s*:\s*(.+)$", s)
        if m:
            if cur is None or in_rules:
                cur = {"agents": [], "rules": []}
                in_rules = False
            cur["agents"].append(m.group(1).strip().lower())
            groups[m.group(1).strip().lower()] = cur
            continue
        if re.match(r"(?i)(allow|disallow)\s*:", s) and cur is not None:
            cur["rules"].append(re.sub(r"\s*:\s*", ": ", s, 1))
            in_rules = True
        elif s and cur is not None and not re.match(r"(?i)(crawl-delay|content-signal)\s*:", s):
            in_rules = True
    star = groups.get("*", {"rules": []})["rules"]
    if any(r.lower() == "disallow: /" for r in star):
        return text, 0  # サイト全体を閉じている（確認用など）ときは何も足さない
    star = [r for r in star if r.lower() != "allow: /"]
    missing = [(b, d) for b, d in AI_SEARCH_BOTS if b.lower() not in groups]
    if not missing:
        return text, 0
    block = ["", "# --- AI検索クローラーを明示的に許可 ---",
             "# ChatGPT・Perplexity・Claude の検索と、利用者の質問に答えるための取得を許可する。",
             "# 専用のグループがあるクローラーは User-agent: * の指定を読まないため、同じ制限をここにも書く。"]
    for b, d in missing:
        block += ["User-agent: " + b]
    block += ["Allow: /"] + star
    body = "\n".join(lines).rstrip("\n")
    sm = [l for l in body.split("\n") if re.match(r"(?i)\s*sitemap\s*:", l)]
    out = body + "\n" + "\n".join(block) + "\n"
    if sitemap and not sm:
        out += "\nSitemap: " + sitemap + "\n"
    return out.replace("\n", nl), len(missing)


def cmd_robots(cfg, check=False):
    target = os.path.join(cfg["root"], cfg.get("robots", "robots.txt"))
    if os.path.exists(target):
        with open(target, encoding="utf-8", newline="") as f:
            old = f.read()
    else:
        old = "User-agent: *\nAllow: /\n"
    new, n = patch_robots(old, cfg.get("sitemap", cfg["base"] + "/sitemap.xml"))
    if new != old and not check:
        with open(target, "w", encoding="utf-8", newline="") as f:
            f.write(new)
    print("robots: AI検索クローラー %d件を追記" % n)
    return int(new != old)


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    check = "--check" in argv
    cfgpath = next((a.split("=", 1)[1] for a in argv if a.startswith("--config=")), None)
    cmd = args[0] if args else "all"
    cfg = load_config(cfgpath)
    if cmd in ("jsonld", "all") and cfg.get("jsonld", True):
        cmd_jsonld(cfg, check)
    if cmd in ("llms", "all") and cfg.get("llms", True):
        cmd_llms(cfg, check)
    if cmd in ("robots", "all") and cfg.get("robots_enabled", True):
        cmd_robots(cfg, check)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv)
