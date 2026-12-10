#!/usr/bin/env python3
"""Offline compiler: .qmd / Markdown -> MathML HTML pages.

Only Pandoc is needed. Subject / chapter inventory lives in book.json.
"""
from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'site'
MANIFEST = json.loads((ROOT/'book.json').read_text(encoding='utf-8'))


def all_pages() -> list[dict]:
    pages = [{'file':'index.qmd','title':'Главная','label':'Главная','subject':None,'category':'Обзор'}]
    for subject in MANIFEST['subjects']:
        pages.append({'file':subject['index'], 'title':subject['title'], 'label':'Обзор предмета',
                      'subject':subject['id'], 'category':subject['title']})
        for page in subject['pages']:
            pages.append({**page,'subject':subject['id'],'category':subject['title']})
    return pages

PAGES = all_pages()

def page_path(qmd: str) -> str:
    return 'index.html' if qmd == 'index.qmd' else qmd.removesuffix('.qmd') + '.html'


def pandoc_html(filepath: Path) -> str:
    args = ['pandoc','-f','markdown+fenced_divs+tex_math_dollars+raw_html+yaml_metadata_block',
            '-t','html5','--mathml','--wrap=none',str(filepath)]
    p = subprocess.run(args, text=True, capture_output=True, check=True)
    return p.stdout


def plain_text(source: str) -> str:
    source = re.sub(r'^---\s*\n.*?\n---\s*\n', '', source, flags=re.S)
    source = re.sub(r'```.*?```', ' ', source, flags=re.S)
    source = re.sub(r'\$\$.*?\$\$', ' ', source, flags=re.S)
    source = re.sub(r'(?<!\\)\$.*?(?<!\\)\$', ' ', source, flags=re.S)
    source = re.sub(r'^:::\s*(?:\{[^}]*\})?\s*$', ' ', source, flags=re.M)
    source = re.sub(r'<[^>]+>', ' ', source)
    source = re.sub(r'!\[([^\]]*)\]\([^)]*\)', r'\1', source)
    source = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', source)
    source = re.sub(r'[#$*`<>|_\\{}\[\]]', ' ', source)
    return re.sub(r'\s+', ' ', source).strip()[:24000]


def nav_html(current: dict, prefix: str) -> str:
    parts = ['<div class="sidebar-caption">Дисциплины</div>']
    for subject in MANIFEST['subjects']:
        open_attr = ' open' if current.get('subject') == subject['id'] else ''
        parts.append(f'<details class="subject-nav"{open_attr}>')
        parts.append(f'<summary>{html.escape(subject["title"])}</summary>')
        parts.append('<ul class="subject-chapters">')
        entries = [{'file': subject['index'], 'title': 'О разделе'}, *subject['pages']]
        for entry in entries:
            active = ' aria-current="page"' if current['file'] == entry['file'] else ''
            href = html.escape(prefix + page_path(entry['file']), quote=True)
            parts.append(f'<li><a href="{href}"{active}>{html.escape(entry["title"])}</a></li>')
        parts.append('</ul></details>')
    return '\n'.join(parts)


def take_manual_toc(fragment: str) -> tuple[str, str, str]:
    """Move a leading Markdown section named «Содержание» into the page TOC.

    Some supplied lectures contain a carefully prepared, deeply nested outline.
    It is more informative than a TOC built only from h2/h3 headings, but it
    must not be shown a second time in the article body.
    """
    pattern = re.compile(
        r'<h2\b[^>]*\sid="(?P<id>[^"]+)"[^>]*>\s*Содержание\s*</h2>\s*'
        r'(?P<body>.*?)(?=<h[12]\b)',
        flags=re.S | re.I,
    )
    match = pattern.search(fragment)
    if not match or 'href="#' not in match.group('body'):
        return '', '', fragment
    outline = match.group('body').strip()
    fragment = fragment[:match.start()] + fragment[match.end():]
    return outline, match.group('id'), fragment.lstrip()


def number_label(markup: str, paragraph: bool = False) -> str:
    def wrap(match):
        symbol = '<span aria-hidden="true">§ </span>' if paragraph and not match[1].startswith('§') else ''
        return f'<span class="section-number">{symbol}{match[1]}</span>{match[2]}'

    return re.sub(r'^((?:§\s*)?\d+(?:\.\d+)*\.?)(\s+)', wrap, markup, count=1)


def make_toc(fragment: str, manual_outline: str, outline_id: str) -> str:
    outline = manual_outline
    if not outline:
        matches = re.findall(r'<h([234])\b[^>]*\sid="([^"]+)"[^>]*>(.*?)</h\1>', fragment, flags=re.S)
        if len(matches) < 2:
            return ''
        links = []
        for level, anchor, label in matches:
            label = re.sub(r'</?a\b[^>]*>|\s+id="[^"]*"', '', label)
            links.append(f'<li class="toc-level-{level}"><a href="#{anchor}">{number_label(label)}</a></li>')
        outline = f'<ul class="toc-links">{"".join(links)}</ul>'
    details_id = f' id="{outline_id}"' if outline_id else ''
    return (f'<details class="page-toc"{details_id} open><summary>На этой странице</summary>'
            f'<nav aria-label="Разделы страницы">{outline}</nav></details>')


def metadata_title(filepath: Path, fallback: str) -> str:
    source = filepath.read_text(encoding='utf8')
    match = re.match(r'^---\s*\n(?P<meta>.*?)\n---\s*(?:\n|$)', source, flags=re.S)
    if not match:
        return fallback
    title = re.search(r'^title:\s*["\']?(.*?)["\']?\s*$', match.group('meta'), flags=re.M)
    return title.group(1).strip() if title else fallback


def prepare_article(fragment: str, title: str, is_lecture: bool) -> tuple[str, str, str]:
    """Ensure each page has a visible title and a single outline."""
    if not re.search(r'<h1\b', fragment):
        fragment = f'<h1 class="lecture-title">{html.escape(title)}</h1>\n' + fragment
    manual_outline, outline_id, fragment = take_manual_toc(fragment)
    toc = make_toc(fragment, manual_outline, outline_id)

    # The page title belongs before its outline. Pandoc otherwise leaves it in
    # the body, while the generator prepends the TOC above it.
    heading = ''
    h1 = re.match(r'\s*(<h1\b.*?</h1>)\s*', fragment, flags=re.S)
    if h1:
        heading = h1.group(1)
        fragment = fragment[h1.end():]
        if is_lecture:
            heading = re.sub(r'^(<h1\b[^>]*>)((?:Лекция|Тема)\s+\d+\.?)(\s+)',
                             r'\1<span class="chapter-kicker">\2</span>\3', heading, flags=re.I)
        heading = f'<header class="chapter-header">{heading}</header>'
    if is_lecture:
        fragment = re.sub(r'(<h([23])\b[^>]*>)(.*?)(</h\2>)',
                          lambda m: m[1] + number_label(m[3], m[2] == '2') + m[4],
                          fragment, flags=re.S)
    return heading, toc, fragment


def format_reading_content(fragment: str) -> str:
    # Pandoc emits native MathML. Give wide expressions and tables their own scroll area.
    fragment = re.sub(r'(<math\b[^>]*\bdisplay="block"[^>]*>.*?</math>)',
                      r'<span class="math-scroll">\1</span>', fragment, flags=re.S)
    fragment = re.sub(r'(<table\b[^>]*>.*?</table>)',
                      r'<div class="table-scroll">\1</div>', fragment, flags=re.S)
    # Plain Pandoc carries the authored callout title as an attribute.
    return re.sub(r'(<div class="[^"]*\bcallout-[\w-]+[^"]*"[^>]*\btitle="([^"]+)"[^>]*>)(?!\s*<div class="callout-)',
                  r'\1<div class="book-block__header">\2</div>', fragment)


def catalog_html() -> str:
    entries = []
    for subject in MANIFEST['subjects']:
        href = html.escape(page_path(subject['index']), quote=True)
        title = html.escape(subject['title'])
        lectures = ''.join(
            f'<li><a href="{html.escape(page_path(page["file"]), quote=True)}">{html.escape(page["title"])}</a></li>'
            for page in subject['pages']
        )
        nested = f'<ul>{lectures}</ul>' if lectures else ''
        entries.append(f'<li><a href="{href}">{title}</a>{nested}</li>')
    return f'<ol class="catalog-list">{"".join(entries)}</ol>'


def rewrite_qmd_links(fragment: str) -> str:
    # Preserve fragment anchors and relative hierarchy; change only links, not text or code.
    return re.sub(r'(href=["\'])([^"\'#?]+)\.qmd(?=[#?"\'])',r'\1\2.html',fragment)


def render_doc(page: dict, idx: int) -> None:
    qmd = page['file']; title=page['title']; cat=page['category']
    target = OUT / page_path(qmd)
    target.parent.mkdir(parents=True, exist_ok=True)
    depth = len(Path(qmd).parts)-1
    prefix = '../'*depth
    filepath = ROOT/qmd
    main = rewrite_qmd_links(pandoc_html(filepath))
    page_heading = metadata_title(filepath, title)
    article_header, toc, main = prepare_article(main, page_heading, page.get('label') == 'Лекция')
    if qmd == 'index.qmd':
        main = re.sub(r'<div id="book-catalog">.*?</div>', catalog_html(), main, count=1, flags=re.S)
        toc = ''
    main = format_reading_content(main)
    subject = next((s for s in MANIFEST['subjects'] if s['id'] == page['subject']),None)
    subject_link = f'<a href="{prefix}{page_path(subject["index"])}">{html.escape(subject["title"])}</a> <span class="crumb-sep">/</span> ' if subject and page['file'] != subject['index'] else ''
    prev = PAGES[idx-1] if idx else None
    nxt = PAGES[idx+1] if idx<len(PAGES)-1 else None
    prev_link = (f'<a class="pager-prev" href="{prefix}{page_path(prev["file"])}"><span>← Предыдущая</span><strong>{html.escape(prev["title"])}</strong></a>' if prev else '<div></div>')
    next_link = (f'<a class="pager-next" href="{prefix}{page_path(nxt["file"])}"><span>Следующая →</span><strong>{html.escape(nxt["title"])}</strong></a>' if nxt else '<div></div>')
    layout_class = ' has-toc' if toc else ''
    page_class = ' home-page' if qmd == 'index.qmd' else ''
    result = f'''<!DOCTYPE html>
<html lang="ru" data-theme="light">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="description" content="Sysuew — электронный университетский учебник">
<title>{html.escape(title)} · Sysuew</title>
<link rel="icon" href="{prefix}favicon.png" type="image/png" sizes="120x120">
<link rel="icon" href="{prefix}favicon.svg" type="image/svg+xml" sizes="any">
<link rel="stylesheet" href="{prefix}styles.css">
<script>try{{let theme=localStorage.getItem('unibook_theme');if(theme==='dark'||theme==='light')document.documentElement.dataset.theme=theme;}}catch(e){{}}</script>
</head>
<body>
<a class="skip-link" href="#main-content">К содержанию</a>
<header class="topbar">
 <div class="topbar-inner">
  <a class="brand" href="{prefix}index.html"><span class="brand-icon" aria-hidden="true">SY</span> Sysuew</a>
  <button type="button" class="menu-toggle" id="menu-btn" aria-controls="sidebar" aria-expanded="false">Разделы</button>
  <a class="catalog-link" href="{prefix}index.html#catalog">Разделы</a>
  <div class="site-search" role="search">
   <div class="search-field"><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></svg><input id="search-input" type="search" autocomplete="off" aria-label="Поиск по учебнику" aria-controls="search-results" placeholder="Поиск по учебнику"><kbd aria-hidden="true">/</kbd></div>
   <div id="search-results" aria-live="polite" hidden></div>
  </div>
  <button type="button" id="theme-btn" class="theme-toggle" aria-pressed="false" aria-label="Тёмная тема" title="Тёмная тема">◐</button>
 </div>
</header>
<div class="shell">
 <aside class="sidebar" id="sidebar">
  <button type="button" class="menu-close" id="menu-close">Закрыть</button>
  <nav class="book-nav" aria-label="Дисциплины и лекции">{nav_html(page,prefix)}</nav>
 </aside>
 <div id="scrim" class="scrim" aria-hidden="true"></div>
 <main class="content-wrap{layout_class}{page_class}" id="main-content" tabindex="-1">
  <article class="content">
   <div class="reading-heading">
{f'<nav class="breadcrumb" aria-label="Путь к странице"><a href="{prefix}index.html">Главная</a> <span class="crumb-sep" aria-hidden="true">/</span> {subject_link}<span aria-current="page">{html.escape(title)}</span></nav>' if subject else ''}
{article_header}
   </div>
{toc}
   <div class="reading-body">
    {main}
    <nav class="page-pager" aria-label="Навигация по страницам">{prev_link}{next_link}</nav>
   </div>
  </article>
 </main>
</div>
<script>window.UNIBOOK_PREFIX={json.dumps(prefix)};</script>
<script src="{prefix}assets/search-data.js"></script>
<script src="{prefix}assets/book.js"></script>
</body></html>'''
    target.write_text(result, encoding='utf8')


def main():
    if not shutil.which('pandoc'):
        raise SystemExit('Необходим Pandoc: sudo apt install pandoc')
    OUT.mkdir(exist_ok=True)
    shutil.copy2(ROOT/'styles.css',OUT/'styles.css')
    for icon in ('favicon.png', 'favicon.svg'):
        shutil.copy2(ROOT/'assets'/icon, OUT/icon)
    (OUT/'assets').mkdir(exist_ok=True)
    shutil.copytree(ROOT/'assets'/'fonts', OUT/'assets'/'fonts', dirs_exist_ok=True)
    for subject in MANIFEST['subjects']:
        subject_dir = Path(subject['index']).parent
        for folder in ('assets', 'images'):
            source = ROOT / subject_dir / folder
            if source.is_dir():
                shutil.copytree(source, OUT / subject_dir / folder, dirs_exist_ok=True)
    search=[]
    for i,page in enumerate(PAGES):
        file=ROOT/page['file']
        if not file.exists(): raise ValueError(f'Нет файла: {file}')
        render_doc(page,i)
        src=file.read_text(encoding='utf8')
        search.append({'title':page['title'],'category':page['category'],
                       'path':page_path(page['file']),'text':plain_text(src)})
    (OUT/'assets'/'search-data.js').write_text('window.UNIBOOK_SEARCH_DATA = '+json.dumps(search,ensure_ascii=False)+';\n',encoding='utf8')
    shutil.copy2(ROOT/'tools'/'book.js',OUT/'assets'/'book.js')
    print(f'Готово: {len(PAGES)} страниц, {len(MANIFEST["subjects"])} предметов. {OUT/"index.html"}')

if __name__=='__main__':
    main()
