// Apply saved tokens before the first paint, including on server-rendered navigation.
(() => {
  const root = document.documentElement;
  const key = 'omnia:appearance:v1';
  const system = matchMedia('(prefers-color-scheme: light)');
  const presets = {
    pure:      [0, 0, 100, 100, 100],
    subtle:    [24, 6, 92, 87, 85],
    balanced:  [68, 3, 96, 72, 106],
    immersive: [88, 1, 105, 65, 115],
    frosted:   [62, 16, 100, 78, 75]
  };
  const fields = ['intensity', 'blur', 'shade', 'opacity', 'saturation'];
  const material = name => Object.fromEntries(fields.map((field, i) => [field, presets[name][i]]));
  const defaults = {theme:'dark', preset:'balanced', image:'', reduced:false, ...material('balanced')};
  const validImage = url => typeof url === 'string' && /^data:image\/(jpeg|png|webp);base64,[a-zA-Z0-9+/]+=*$/.test(url);
  let saved = {...defaults};
  try {
    const value = JSON.parse(localStorage.getItem(key));
    if (value && fields.every(field => Number.isFinite(value[field])) &&
        ['light', 'dark', 'system'].includes(value.theme)) {
      saved = {...defaults, ...value, image:validImage(value.image) ? value.image : ''};
    }
  } catch { /* Private browsing can disable storage. */ }
  let draft = {...saved};
  let background;
  function apply() {
    const light = draft.theme === 'system' ? system.matches : draft.theme === 'light';
    root.dataset.theme = light ? 'light' : 'dark';
    root.classList.toggle('reduced', !!draft.reduced);
    document.querySelector('meta[name="theme-color"]').content = light ? '#edf1f6' : '#0b0e14';
    for (const field of fields) {
      root.style.setProperty('--' + field, draft[field] + (field === 'blur' ? 'px' : '%'));
    }
    if (background !== draft.image) {
      background = draft.image;
      if (background) root.style.setProperty('--wallpaper', 'url("' + background + '")');
      else root.style.removeProperty('--wallpaper');
    }
  }
  apply();
  system.addEventListener('change', apply);

  document.addEventListener('DOMContentLoaded', () => {
    const dialog = document.querySelector('#appearance');
    if (!dialog.showModal) return;
    const form = dialog.querySelector('form');
    const controls = form.elements;
    const trigger = document.querySelector('.settings');
    const alert = form.querySelector('.error');
    const remove = form.querySelector('[data-remove]');
    const save = form.querySelector('[type=submit]');
    const toast = document.querySelector('.toast');
    let timer;
    let request = 0;

    function preview() {
      controls.theme.value = draft.theme;
      controls.preset.value = draft.preset;
      controls.reduced.checked = draft.reduced;
      for (const field of fields) {
        const input = controls[field];
        input.value = draft[field];
        input.nextElementSibling.value = input.value + input.dataset.unit;
      }
      remove.hidden = !draft.image;
      form.querySelector('[data-source]').textContent = draft.image ? 'Imagem personalizada' : 'Ondas de safira';
      apply();
    }
    function clearFile() {
      request++;
      save.disabled = false;
      controls.wallpaper.value = '';
      alert.textContent = '';
    }
    trigger.hidden = false;
    trigger.addEventListener('click', () => {
      draft = {...saved};
      preview();
      dialog.showModal();
    });
    form.addEventListener('input', ({target}) => {
      const name = target.name;
      if (name === 'wallpaper') return;
      if (fields.includes(name)) Object.assign(draft, {[name]:target.valueAsNumber, preset:'custom'});
      if (name === 'theme') draft.theme = target.value;
      if (name === 'reduced') draft.reduced = target.checked;
      if (name === 'preset') Object.assign(draft, material(target.value), {preset:target.value});
      preview();
    });
    controls.wallpaper.addEventListener('change', async () => {
      const file = controls.wallpaper.files[0];
      if (!file) return;
      const id = ++request;
      alert.textContent = '';
      save.disabled = true;
      try {
        if (file.size > 1500000) throw Error();
        const url = await new Promise((resolve,reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(reader.result);
          reader.onerror = reject;
          reader.readAsDataURL(file);
        });
        if (!validImage(url)) throw Error();
        const image = new Image();
        image.src = url;
        await image.decode();
        if (id !== request) return;
        if (!draft.intensity) Object.assign(draft, material('balanced'), {preset:'balanced'});
        draft.image = url;
        preview();
      } catch {
        if (id === request) alert.textContent = 'Escolha uma imagem JPEG, PNG ou WebP válida de até 1,5 MB.';
      } finally {
        if (id === request) save.disabled = false;
      }
    });
    remove.onclick = () => { clearFile(); draft.image = ''; preview(); };
    form.querySelector('[data-reset]').onclick = () => { clearFile(); draft = {...defaults}; preview(); };
    form.querySelector('[data-dismiss]').onclick = () => dialog.close();
    dialog.addEventListener('close', () => {
      clearFile();
      draft = {...saved};
      apply();
    });
    form.addEventListener('submit', event => {
      event.preventDefault();
      if (save.disabled) return;
      try {
        localStorage.setItem(key, JSON.stringify(draft));
      } catch {
        alert.textContent = 'Falha ao salvar. Verifique o armazenamento local ou tente uma imagem menor.';
        return;
      }
      saved = {...draft};
      dialog.close();
      toast.textContent = 'Aparência salva';
      clearTimeout(timer);
      timer = setTimeout(() => { toast.textContent = ''; }, 2500);
    });
  });
})();
