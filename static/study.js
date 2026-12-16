(() => {
  const account = document.body.dataset.userId;
  const storage = {
    read(key) { try { return localStorage.getItem('slovo:' + account + ':' + key); } catch { return null; } },
    write(key, value) { try { localStorage.setItem('slovo:' + account + ':' + key, value); } catch { /* Optional. */ } }
  };
  const clean = value => value.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '').replace(/[’']/g, ' ').trim();
  const lessons = document.querySelector('[data-lesson-picker]');
  lessons?.addEventListener('change', () => location.assign(lessons.value));
  const catalog = document.querySelector('[data-catalog]');
  if (catalog) {
    const input = catalog.querySelector('input[type=search]');
    const buttons = catalog.querySelectorAll('[data-filter]');
    const picker = catalog.querySelector('[data-theme-picker]');
    const level = catalog.querySelector('[data-level-picker]');
    level.addEventListener('change', filter);
    let theme = picker.value;
    picker.addEventListener('change', () => { theme = picker.value; filter(); });
    function filter() {
      const query = clean(input.value);
      let count = 0;
      for (const list of catalog.querySelectorAll('[data-theme-name]')) {
        const match = !theme || theme === list.dataset.themeName;
        let shown = 0;
        for (const row of list.querySelectorAll('[data-search]')) {
          row.hidden = !match || (level.value && level.value !== row.dataset.level) || !clean(row.dataset.search).includes(query);
          if (!row.hidden) shown++;
        }
        list.hidden = !shown;
        count += shown;
      }
      for (const group of catalog.querySelectorAll('[data-filter-group]')) {
        group.hidden = !group.querySelector('[data-theme-name]:not([hidden])');
      }
      catalog.querySelector('[data-empty]').hidden = count > 0 || !catalog.querySelector('[data-search]');
      buttons.forEach(b => b.setAttribute('aria-pressed', b.dataset.filter === theme));
    }
    buttons.forEach(b => b.addEventListener('click', () => { theme = picker.value = b.dataset.filter; filter(); }));
    input.addEventListener('input', filter);
    filter();
  }
  const training = document.querySelector('.training-sheet select[name=sheet]');
  if (training) {
    const update = () => { document.querySelector('[data-show-sheet]').href = training.selectedOptions[0].dataset.link; };
    training.addEventListener('change', update);
    update();
  }
  for (const view of document.querySelectorAll('[data-sheet],[data-passages]')) {
    const pages = Array.from(view.querySelectorAll('[data-detail],[data-passage]'));
    if (!pages.length) continue;
    const key = view.dataset.sheet ? 'sheet:' + view.dataset.sheet : 'passage:' + view.dataset.passages;
    let index = 0;
    function open(n, scroll = false) {
      index = (n + pages.length) % pages.length;
      pages.forEach((page,i) => { page.hidden = i !== index; });
      view.querySelectorAll('[data-pick]').forEach(b => b.setAttribute('aria-pressed', Number(b.dataset.pick) === index));
      storage.write(key, index);
      if (scroll) view.scrollIntoView({block: 'start'});
    }
    view.addEventListener('click', event => {
      const b = event.target.closest('[data-pick],[data-move]');
      if (!b) return;
      const n = b.hasAttribute('data-pick') ? Number(b.dataset.pick) : index + Number(b.dataset.move);
      open(n, view.hasAttribute('data-passages') || matchMedia('(max-width: 950px)').matches);
    });
    open(Number(storage.read(key)) || 0);
    for (const box of view.querySelectorAll('[data-show]')) {
      const pref = 'book:' + box.dataset.show;
      if (storage.read(pref) !== null) box.checked = storage.read(pref) === '1';
      function toggle() {
        view.classList.toggle('hide-' + box.dataset.show, !box.checked);
        storage.write(pref, Number(box.checked));
      }
      box.addEventListener('change', toggle);
      toggle();
    }
  }
})();
