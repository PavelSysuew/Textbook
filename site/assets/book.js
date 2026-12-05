(() => {
  'use strict';

  const input = document.querySelector('#search-input');
  const results = document.querySelector('#search-results');
  const sidebar = document.querySelector('#sidebar');
  const scrim = document.querySelector('#scrim');
  const menu = document.querySelector('#menu-btn');
  const closeButton = document.querySelector('#menu-close');
  const theme = document.querySelector('#theme-btn');
  const topbar = document.querySelector('.topbar');
  const main = document.querySelector('main');
  const desktop = matchMedia('(min-width: 960px)');
  const wide = matchMedia('(min-width: 1280px)');
  const prefix = window.UNIBOOK_PREFIX || '';
  const pages = window.UNIBOOK_SEARCH_DATA || [];
  let menuOpen = false;

  function setMenu(open, restoreFocus = true) {
    if (open === menuOpen) return;
    menuOpen = open;
    sidebar.classList.toggle('open', open);
    scrim.classList.toggle('show', open);
    document.body.classList.toggle('menu-open', open);
    menu.setAttribute('aria-expanded', String(open));
    topbar.inert = main.inert = open;
    if (open) {
      sidebar.setAttribute('role', 'dialog');
      sidebar.setAttribute('aria-modal', 'true');
      sidebar.setAttribute('aria-label', 'Разделы учебника');
      closeButton.focus();
    } else {
      sidebar.removeAttribute('role');
      sidebar.removeAttribute('aria-modal');
      sidebar.removeAttribute('aria-label');
      if (restoreFocus) menu.focus();
    }
  }

  menu.addEventListener('click', () => setMenu(!menuOpen));
  closeButton.addEventListener('click', () => setMenu(false));
  scrim.addEventListener('click', () => setMenu(false));
  desktop.addEventListener('change', () => setMenu(false, !desktop.matches));

  function updateThemeButton() {
    theme.setAttribute('aria-pressed', String(document.documentElement.dataset.theme === 'dark'));
  }
  updateThemeButton();
  theme.addEventListener('click', () => {
    const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = next;
    updateThemeButton();
    try { localStorage.setItem('unibook_theme', next); } catch {}
  });

  function normalize(value) {
    return value.toLocaleLowerCase('ru').replace(/ё/g, 'е');
  }

  function excerpt(text, query) {
    const position = normalize(text).indexOf(query);
    const start = Math.max(0, position - 55);
    return (start ? '…' : '') + text.slice(start, start + 145) +
      (start + 145 < text.length ? '…' : '');
  }

  function updateSearch() {
    const query = normalize(input.value.trim());
    results.replaceChildren();
    results.hidden = query.length < 2;
    if (results.hidden) return;

    const hits = pages.filter(page =>
      normalize(`${page.title} ${page.category} ${page.text}`).includes(query)).slice(0, 12);
    if (!hits.length) {
      const empty = document.createElement('div');
      empty.className = 'search-empty';
      empty.textContent = 'Совпадений не найдено';
      results.append(empty);
      return;
    }

    for (const page of hits) {
      const link = document.createElement('a');
      link.className = 'search-item';
      link.href = prefix + page.path;
      const title = document.createElement('strong');
      title.textContent = page.title;
      const category = document.createElement('small');
      category.textContent = page.category;
      const snippet = document.createElement('em');
      snippet.textContent = excerpt(page.text, query);
      link.append(title, category, snippet);
      results.append(link);
    }
  }

  input.addEventListener('input', updateSearch);
  input.addEventListener('focus', updateSearch);
  document.addEventListener('pointerdown', event => {
    if (!event.target.closest('.site-search')) results.hidden = true;
  });
  document.addEventListener('focusin', event => {
    if (!event.target.closest('.site-search')) results.hidden = true;
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      if (menuOpen) setMenu(false);
      else if (!results.hidden) {
        if (results.contains(document.activeElement)) input.focus();
        results.hidden = true;
      }
      return;
    }

    if (menuOpen && event.key === 'Tab') {
      const links = Array.from(sidebar.querySelectorAll('button, summary, a[href]'))
        .filter(element => element.getClientRects().length);
      const first = links[0];
      const last = links.at(-1);
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }

    const focused = document.activeElement;
    const editing = focused.matches('input, textarea, select') || focused.isContentEditable;
    if (event.key === '/' && !editing && !event.ctrlKey && !event.metaKey && !event.altKey) {
      event.preventDefault();
      setMenu(false, false);
      input.focus();
    }
  });

  const outline = document.querySelector('.page-toc');
  if (outline) {
    const outlineNav = outline.querySelector('nav');
    const headings = [...outline.querySelectorAll('a[href^="#"]')].map(link => ({
      link,
      target: document.getElementById(decodeURIComponent(link.hash.slice(1))),
    })).filter(entry => entry.target);
    headings.sort((a, b) => {
      if (a.target === b.target) return 0;
      return a.target.compareDocumentPosition(b.target) & Node.DOCUMENT_POSITION_PRECEDING ? 1 : -1;
    });

    let activeLink;
    function highlightSection() {
      const threshold = topbar.getBoundingClientRect().bottom + 32;
      let nextLink;
      for (const { link, target } of headings) {
        if (target.getBoundingClientRect().top > threshold) break;
        nextLink = link;
      }
      if (scrollY + innerHeight >= document.documentElement.scrollHeight - 2) {
        const visible = headings.filter(({ target }) => {
          const top = target.getBoundingClientRect().top;
          return top >= topbar.offsetHeight && top < innerHeight;
        });
        const destination = visible.find(({ link }) => link.hash === location.hash);
        nextLink = (destination || visible.at(-1))?.link || nextLink;
      }
      if (nextLink === activeLink) return;
      activeLink?.removeAttribute('aria-current');
      nextLink?.setAttribute('aria-current', 'location');
      activeLink = nextLink;
      if (nextLink && outline.open && wide.matches) {
        const item = nextLink.getBoundingClientRect();
        const visible = outlineNav.getBoundingClientRect();
        if (item.top < visible.top) outlineNav.scrollTop += item.top - visible.top;
        if (item.bottom > visible.bottom) outlineNav.scrollTop += item.bottom - visible.bottom;
      }
    }

    outline.open = wide.matches;
    wide.addEventListener('change', () => { outline.open = wide.matches; });
    for (const { link, target } of headings) {
      link.addEventListener('click', () => {
        if (wide.matches) return;
        outline.open = false;
        if (!target.hasAttribute('tabindex')) target.tabIndex = -1;
        target.focus({ preventScroll: true });
      });
    }
    let frame;
    window.addEventListener('scroll', () => {
      if (frame) return;
      frame = requestAnimationFrame(() => {
        frame = null;
        highlightSection();
      });
    }, { passive: true });
    window.addEventListener('hashchange', highlightSection);
    window.addEventListener('resize', highlightSection);
    document.fonts.ready.then(highlightSection);
    highlightSection();
  }

  const scrollers = document.querySelectorAll('.math-scroll, .table-scroll, .content pre');
  const scrollObserver = new ResizeObserver(entries => {
    for (const { target } of entries) {
      if (target.scrollWidth > target.clientWidth + 1) target.tabIndex = 0;
      else target.removeAttribute('tabindex');
    }
  });
  scrollers.forEach(element => scrollObserver.observe(element));

  // Keep ordinary inline formulas on the text baseline. Wrap only those
  // wider than their entire line, including after rotating a phone.
  const inlineFormulas = document.querySelectorAll('.content math[display="inline"]');
  function fitInlineMath() {
    for (const math of inlineFormulas) {
      const wrapper = math.parentElement.closest('.inline-math-scroll');
      const container = wrapper?.parentElement || math.parentElement;
      const line = container.closest('p, li, th, td, h2, h3, h4') || container;
      if (!line.clientWidth) continue;
      const width = math.getBoundingClientRect().width;
      if (width > line.clientWidth && !wrapper) {
        const scroll = document.createElement('span');
        scroll.className = 'inline-math-scroll';
        math.before(scroll);
        scroll.append(math);
        scrollObserver.observe(scroll);
      } else if (wrapper && width <= line.clientWidth) {
        scrollObserver.unobserve(wrapper);
        wrapper.replaceWith(math);
      }
    }
  }
  window.addEventListener('resize', fitInlineMath);
  outline?.addEventListener('toggle', fitInlineMath);
  document.fonts.ready.then(fitInlineMath);
})();
