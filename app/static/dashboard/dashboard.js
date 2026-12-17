// Navigation and filtering continue to work as ordinary links and GET forms.
function setupCommands() {
  const dialog = document.querySelector('#commands');
  if (!dialog.showModal) return;
  const trigger = document.querySelector('[data-command]');
  const input = dialog.querySelector('input');
  const search = dialog.querySelector('[type=submit]');
  const links = [...dialog.querySelectorAll('a')];
  const normalize = text => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
  let opener;
  let selected;

  function select(item) {
    selected?.classList.remove('selected');
    selected = item;
    selected?.classList.add('selected');
    dialog.querySelector('[role=status]').textContent = selected?.textContent ?? '';
    selected?.scrollIntoView({block: 'nearest'});
  }

  function filter() {
    const term = normalize(input.value.trim());
    search.hidden = !term;
    for (const link of links) link.hidden = !normalize(link.textContent).includes(term);
    select(term ? search : links[0]);
  }

  function open() {
    if (document.querySelector('dialog[open]')) return;
    opener = document.activeElement;
    input.value = '';
    dialog.showModal();
    filter();
  }

  if (/Mac|iPhone|iPad/.test(navigator.platform)) trigger.querySelector('kbd').textContent = '⌘ K';
  trigger.hidden = false;
  trigger.addEventListener('click', open);
  document.addEventListener('keydown', event => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      open();
    }
  });
  dialog.querySelector('[type=button]').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => opener?.focus({preventScroll: true}));
  for (const link of links) link.addEventListener('click', () => dialog.close());
  input.addEventListener('input', filter);
  input.addEventListener('keydown', event => {
    if (event.isComposing) return;
    if (event.key === 'Enter' && selected !== search) {
      event.preventDefault();
      selected?.click();
    }
    if (!['ArrowDown','ArrowUp'].includes(event.key)) return;
    event.preventDefault();
    const items = [search, ...links].filter(item => !item.hidden);
    const next = items.indexOf(selected) + (event.key === 'ArrowDown' ? 1 : -1);
    select(items[(next + items.length) % items.length]);
  });
}

function setupChart() {
  const period = document.querySelector('.period');
  if (!period) return;
  const graph = document.querySelector('.graph');
  const samples = [...graph.querySelectorAll('.sample')];
  period.hidden = false;
  for (const button of period.children) {
    button.addEventListener('click', () => {
      const days = Number(button.dataset.days);
      const counts = samples.slice(-days).map(sample => Number(sample.dataset.count));
      const max = Math.max(1, ...counts);
      graph.classList.toggle('week', days === 7);
      graph.querySelector('.peak').textContent = max;
      samples.forEach((sample, i) => {
        sample.hidden = i < samples.length - days;
        sample.querySelector('i').style.height = sample.dataset.count / max * 100 + '%';
      });
      document.querySelector('#days').textContent = days;
      document.querySelector('#volume').textContent = counts.reduce((a, b) => a + b, 0);
      for (const option of period.children) option.setAttribute('aria-pressed', option === button);
    });
  }
  for (const sample of samples) {
    sample.addEventListener('click', () => sample.focus({preventScroll:true}));
  }
}

function setupNavigation() {
  const toggle = document.querySelector('.rail-toggle');
  const narrow = matchMedia('(max-width:1023px), (max-height:660px)');
  const key = 'omnia:compact-menu';
  let compact = false;
  let mobileOpen = false;
  function render() {
    const expanded = narrow.matches ? mobileOpen : !compact;
    document.body.classList.toggle('compact', compact);
    toggle.setAttribute('aria-expanded', String(expanded));
    toggle.setAttribute('aria-label', expanded ? 'Recolher menu' : 'Expandir menu');
  }
  try {
    compact = localStorage.getItem(key) === 'true';
  } catch {
    // Storage is optional.
  }
  render();
  narrow.addEventListener('change', render);
  toggle.hidden = false;
  toggle.addEventListener('click', () => {
    if (narrow.matches) {
      mobileOpen = !mobileOpen;
      render();
      return;
    }
    compact = !compact;
    document.body.classList.add('resizing');
    render();
    try {
      localStorage.setItem(key, String(compact));
    } catch {
      // The menu also works when storage is disabled.
    }
  });
}

function setupMetrics() {
  // Store only numerical totals for the current tab to detect changes on reload.
  const totals = document.querySelectorAll('[data-metric]');
  if (!totals.length) return;
  try {
    const key = 'omnia:previous-totals';
    const previous = JSON.parse(sessionStorage.getItem(key) || '{}');
    const current = {};
    for (const total of totals) {
      const name = total.dataset.metric;
      current[name] = total.textContent;
      if (previous[name] !== undefined && previous[name] !== current[name]) {
        total.classList.add('changed');
      }
    }
    sessionStorage.setItem(key, JSON.stringify(current));
  } catch {
    // Storage is optional in private browsing contexts.
  }
}

function setupFilters() {
  const toggle = document.querySelector('.more-filters');
  if (!toggle) return;
  const fields = document.querySelector('#extra-filters');
  const narrow = matchMedia('(max-width:760px)');
  let expanded = [...fields.querySelectorAll('input,select')].some(input => input.value);
  function render() {
    toggle.hidden = !narrow.matches;
    fields.hidden = narrow.matches && !expanded;
    toggle.setAttribute('aria-expanded', String(!fields.hidden));
  }
  render();
  narrow.addEventListener('change', render);
  toggle.addEventListener('click', () => {
    expanded = !expanded;
    render();
  });
}

setupFilters();
setupNavigation();
setupMetrics();
setupCommands();
setupChart();

// Ordinary document navigations keep native history, focus and form handling.
document.addEventListener('click', event => {
  const link = event.target.closest('a[href]');
  if (!link || event.defaultPrevented || event.button || event.ctrlKey || event.metaKey ||
      event.shiftKey || event.altKey || link.target || link.hash || link.origin !== location.origin) return;
  document.body.classList.add('loading');
});
document.addEventListener('submit', event => {
  if (!event.defaultPrevented && event.target.method === 'get') document.body.classList.add('loading');
});
window.addEventListener('pageshow', () => document.body.classList.remove('loading'));
