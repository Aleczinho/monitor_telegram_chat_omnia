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
    if (dialog.open) return;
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

function setupLighting() {
  const effects = matchMedia('(hover:hover) and (pointer:fine) and (min-width:1024px) and (prefers-reduced-motion:no-preference)');
  document.addEventListener('visibilitychange', () => {
    document.body.classList.toggle('paused', document.hidden);
  });
  for (const panel of document.querySelectorAll('.metrics,.shine')) {
    let frame;
    panel.addEventListener('pointermove', event => {
      if (!effects.matches || frame) return;
      frame = requestAnimationFrame(() => {
        frame = null;
        const rect = panel.getBoundingClientRect();
        panel.style.setProperty('--x', event.clientX - rect.left + 'px');
        panel.style.setProperty('--y', event.clientY - rect.top + 'px');
      });
    });
  }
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

setupMetrics();
setupCommands();
setupChart();
setupLighting();
