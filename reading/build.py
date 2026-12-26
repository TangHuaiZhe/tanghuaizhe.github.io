#!/usr/bin/env python3
"""把 Notion 主题阅读库的书籍解读生成静态站点（reading/ 目录）。

用法：python3 reading/build.py
输入：reading/_src/manifest.json（主题 / 书目 / Notion 页面 ID）
      reading/_src/notes/<slug>.md（已搬运的正文，Notion 风格 Markdown）
输出：reading/index.html、reading/topic/<slug>/index.html、reading/notes/<slug>/index.html
"""

import html
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "_src"
NOTES_SRC = SRC / "notes"
SITE_TITLE = "读书笔记"
SITE_BASE = "/reading"


def load_manifest():
    return json.loads((SRC / "manifest.json").read_text(encoding="utf-8"))


def slugify(title):
    s = title.strip()
    s = re.sub(r"[《》（）()「」『』【】\[\]：:，,。.、；;！!？?“”\"'‘’｜|/\\\-–—~·]+", "-", s)
    s = re.sub(r"\s+", "-", s)
    s = re.sub(r"-{2,}", "-", s).strip("-")
    return s or "note"


def build_index(manifest):
    """返回 (topics, slug->book) 结构，slug 唯一化。"""
    topics = []
    seen = {}
    for t in manifest["topics"]:
        tslug = slugify(t["name"])
        books = []
        for title, page_id in t["books"]:
            s = slugify(title)
            if s in seen:
                seen[s] += 1
                s = f"{s}-{seen[s]}"
            else:
                seen[s] = 1
            books.append(
                {
                    "title": title,
                    "id": page_id,
                    "slug": s,
                    "url": f"https://app.notion.com/p/{page_id}",
                    # page_id 以 local: 开头表示本站自有笔记，没有 Notion 原文页
                    "local": page_id.startswith("local:"),
                    "topic": t["name"],
                    "topic_slug": tslug,
                    "topic_icon": t["icon"],
                    "mirrored": (NOTES_SRC / f"{s}.md").exists(),
                }
            )
        topics.append(
            {
                "name": t["name"],
                "slug": tslug,
                "icon": t["icon"],
                "desc": t["desc"],
                "books": books,
            }
        )
    return topics


# ---------- Markdown（Notion 风格）转 HTML ----------

def norm(s):
    s = s.replace("\\_", "_").replace("\\[", "[").replace("\\]", "]")
    s = s.replace("\\*", "*").replace("\\#", "#").replace("\\|", "|").replace("\\-", "-")
    return s


def inline(s):
    s = norm(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"==(.+?)==", r"<mark>\1</mark>", s)
    s = re.sub(r"(?<![\w])_([^_\n]+?)_(?![\w])", r"<em>\1</em>", s)
    s = re.sub(r"(?<!`)\b_\b(?!`)", " ", s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', s)
    return s.strip()


def is_table_sep(line):
    return bool(re.match(r"^\s*\|?[\s:|-]*-[\s:|-]*\|?\s*$", line)) and "-" in line


def split_row(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in line.split("|")]


def md_to_html(text):
    lines = text.split("\n")
    out = []
    i = 0
    para = []
    list_stack = []  # [(level, tag)]

    def flush_para():
        if para:
            joined = "<br>".join(inline(x) for x in para if x.strip())
            if joined.strip():
                out.append(f"<p>{joined}</p>")
            para.clear()

    def close_one():
        lvl, tag_, li_open = list_stack.pop()
        if li_open:
            out.append("</li>")
        out.append(f"</{tag_}>")

    def close_lists(level=0):
        while list_stack and list_stack[-1][0] >= level:
            close_one()

    while i < len(lines):
        raw = lines[i]
        line = raw.rstrip()
        stripped = line.strip()

        if not stripped:
            flush_para()
            i += 1
            continue

        low = stripped.lower()
        if low in ("<p>", "</p>", "<p/>", "<p />"):
            i += 1
            continue

        m = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m:
            flush_para()
            close_lists()
            lvl = min(max(len(m.group(1)), 2), 4)
            out.append(f"<h{lvl}>{inline(m.group(2))}</h{lvl}>")
            i += 1
            continue

        if re.match(r"^(-{3,}|\*{3,}|_{3,})$", stripped):
            flush_para()
            close_lists()
            out.append("<hr>")
            i += 1
            continue

        if "|" in stripped and i + 1 < len(lines) and is_table_sep(lines[i + 1]):
            flush_para()
            close_lists()
            head = split_row(stripped)
            i += 2
            rows = []
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(split_row(lines[i]))
                i += 1
            out.append('<div class="table-wrap"><table><thead><tr>')
            out.extend(f"<th>{inline(c)}</th>" for c in head)
            out.append("</tr></thead><tbody>")
            for r in rows:
                out.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>")
            out.append("</tbody></table></div>")
            continue

        if stripped.startswith(">"):
            flush_para()
            close_lists()
            buf = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            body = " ".join(x.strip() for x in buf if x.strip())
            if body.strip():
                out.append(f"<blockquote><p>{inline(body)}</p></blockquote>")
            continue

        m = re.match(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$", line)
        if m:
            flush_para()
            indent = len(m.group(1).replace("\t", "  "))
            level = max(1, indent // 2 + 1)
            tag = "ul" if m.group(2) in "-*+" else "ol"
            while list_stack and list_stack[-1][0] > level:
                close_one()
            if not list_stack or list_stack[-1][0] < level:
                out.append(f"<{tag}>")
                list_stack.append([level, tag, False])
            elif list_stack[-1][1] != tag:
                close_one()
                out.append(f"<{tag}>")
                list_stack.append([level, tag, False])
            elif list_stack[-1][2]:
                out.append("</li>")
                list_stack[-1][2] = False
            out.append(f"<li>{inline(m.group(3))}")
            list_stack[-1][2] = True
            i += 1
            continue

        if list_stack and line.startswith("  ") and not stripped.startswith("<") and not stripped.startswith("|"):
            out[-1] = out[-1] + " " + inline(stripped)
            i += 1
            continue

        if "::" in stripped and stripped.count("::") == 1 and len(stripped) > 3:
            flush_para()
            close_lists()
            q, a = stripped.split("::", 1)
            out.append(
                f'<div class="flash"><p class="flash-q">{inline(q)}</p>'
                f'<p class="flash-a">{inline(a)}</p></div>'
            )
            i += 1
            continue

        if stripped.startswith("<") and re.match(r"^</?[a-zA-Z]", stripped):
            flush_para()
            close_lists()
            out.append(norm(stripped))
            i += 1
            continue

        if list_stack:
            close_lists()
        para.append(stripped)
        i += 1

    flush_para()
    close_lists()
    return "\n".join(out)


# ---------- 页面模板 ----------

PAGE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<meta name="description" content="{desc}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:type" content="article">
<link rel="stylesheet" href="{base}/assets/reading.css">
</head>
<body>
<main>
{content}
<footer class="foot">
<p>读书笔记 · <a href="https://tanghuaizhe.github.io/">NullPointException</a> · 内容搬运自 Notion「主题阅读库」</p>
</footer>
</main>
</body>
</html>
"""


def write_page(path, title, desc, content, base=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        PAGE.format(title=html.escape(title), desc=html.escape(desc, quote=True), content=content, base=base),
        encoding="utf-8",
    )


def shelf_page(topics):
    total = sum(len(t["books"]) for t in topics)
    mirrored = sum(1 for t in topics for b in t["books"] if b["mirrored"])
    chips = "".join(
        f'<a href="#{t["slug"]}">{t["icon"]} {html.escape(t["name"])}<span>{len(t["books"])}</span></a>'
        for t in topics
    )
    sections = []
    for t in topics:
        done = sum(1 for b in t["books"] if b["mirrored"])
        cards = []
        for b in t["books"]:
            if b["mirrored"]:
                href = f'{SITE_BASE}/notes/{b["slug"]}/'
                tag = '<span class="tag tag--local">本站全文</span>'
                extra = ""
            else:
                href = b["url"]
                tag = '<span class="tag">Notion 原文</span>'
                extra = ' target="_blank" rel="noopener"'
            cards.append(
                f'<a class="card" href="{href}"{extra}><h3>{html.escape(b["title"])}</h3>'
                f'<p class="card-meta">{tag}</p></a>'
            )
        sections.append(
            f'<section class="topic" id="{t["slug"]}">'
            f'<header class="topic-head"><div><p class="kicker">{t["icon"]} 主题</p>'
            f'<h2>{html.escape(t["name"])}</h2><p class="topic-desc">{html.escape(t["desc"])}</p></div>'
            f'<p class="topic-count">已发布 {done} / {len(t["books"])}</p></header>'
            f'<div class="grid">{"".join(cards)}</div></section>'
        )
    content = f"""<header class="top">
<p class="eyebrow">Reading Notes · 读书笔记</p>
<h1>读书笔记</h1>
<p class="lead">按 Notion「主题阅读库」的 15 个主题归档的书籍解读：{total} 篇，其中 {mirrored} 篇已搬运全文，其余直接链回 Notion 原文。</p>
<div class="stats">
<div><span>主题</span><strong>{len(topics)}</strong></div>
<div><span>书目 / 笔记</span><strong>{total}</strong></div>
<div><span>本站全文</span><strong>{mirrored}</strong></div>
<div><span>来源</span><strong>Notion</strong></div>
</div>
<p class="meta">每篇保留原始正文与结构；分类沿用 Notion 的主题书架，未做重新归类。</p>
</header>
<nav class="chips" aria-label="主题导航">{chips}</nav>
{''.join(sections)}
"""
    write_page(ROOT / "index.html", f"{SITE_TITLE}｜NullPointException", "按主题归档的书籍解读与读书笔记。", content, base=SITE_BASE)


def topic_page(t, idx, topics):
    cards = []
    for b in t["books"]:
        if b["mirrored"]:
            href = f'{SITE_BASE}/notes/{b["slug"]}/'
            tag = '<span class="tag tag--local">本站全文</span>'
            extra = ""
        else:
            href = b["url"]
            tag = '<span class="tag">Notion 原文</span>'
            extra = ' target="_blank" rel="noopener"'
        cards.append(
            f'<a class="card" href="{href}"{extra}><h3>{html.escape(b["title"])}</h3>'
            f'<p class="card-meta">{tag}</p></a>'
        )
    prev_t = topics[idx - 1] if idx > 0 else None
    next_t = topics[idx + 1] if idx + 1 < len(topics) else None
    nav = []
    if prev_t:
        nav.append(f'<a href="{SITE_BASE}/topic/{prev_t["slug"]}/">← {html.escape(prev_t["name"])}</a>')
    nav.append(f'<a href="{SITE_BASE}/">全部主题</a>')
    if next_t:
        nav.append(f'<a href="{SITE_BASE}/topic/{next_t["slug"]}/">{html.escape(next_t["name"])} →</a>')
    content = f"""<header class="top">
<p class="crumb"><a href="{SITE_BASE}/">读书笔记</a> / {t["icon"]} {html.escape(t["name"])}</p>
<h1>{html.escape(t["name"])}</h1>
<p class="lead">{html.escape(t["desc"])}</p>
<p class="meta">{len(t['books'])} 篇 · 已发布 {sum(1 for b in t['books'] if b['mirrored'])} 篇全文</p>
</header>
<div class="grid">{"".join(cards)}</div>
<nav class="pager">{''.join(nav)}</nav>
"""
    write_page(ROOT / "topic" / t["slug"] / "index.html", f'{t["name"]}｜读书笔记', t["desc"], content, base=SITE_BASE)


def note_page(b, body_html):
    if b.get("local"):
        source = "本站原创深度阅读报告 · 未使用原书全文"
    else:
        source = f'搬运自 Notion · <a href="{b["url"]}" target="_blank" rel="noopener">查看原文</a>'
    content = f"""<header class="top">
<p class="crumb"><a href="{SITE_BASE}/">读书笔记</a> / <a href="{SITE_BASE}/topic/{b['topic_slug']}/">{b['topic_icon']} {html.escape(b['topic'])}</a></p>
<h1>{html.escape(b["title"])}</h1>
<p class="meta">{source}</p>
</header>
<article class="prose">
{body_html}
</article>
<nav class="pager"><a href="{SITE_BASE}/topic/{b['topic_slug']}/">← 返回「{html.escape(b['topic'])}」</a><a href="{SITE_BASE}/">全部主题</a></nav>
"""
    write_page(ROOT / "notes" / b["slug"] / "index.html", f'{b["title"]}｜读书笔记', f'{b["topic"]}主题下的书籍解读：{b["title"]}', content, base=SITE_BASE)


def main():
    manifest = load_manifest()
    topics = build_index(manifest)
    for stale in (ROOT / "topic", ROOT / "notes"):
        if stale.exists():
            shutil.rmtree(stale)
    shelf_page(topics)
    for idx, t in enumerate(topics):
        topic_page(t, idx, topics)
    count = 0
    for t in topics:
        for b in t["books"]:
            src = NOTES_SRC / f"{b['slug']}.md"
            if not src.exists():
                continue
            raw = src.read_text(encoding="utf-8")
            raw = re.sub(r"^>?\s*Obsidian 来源：.*$", "", raw, flags=re.M)
            note_page(b, md_to_html(raw))
            count += 1
    print(f"topics={len(topics)} notes={count}")


if __name__ == "__main__":
    main()
