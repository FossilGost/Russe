/* One volume for pronunciation and feedback, kept across visits. */
(() => {
  const slider = document.getElementById('app-volume');
  const output = document.getElementById('volume-value');
  const mute = document.getElementById('volume-mute');
  if (!slider) return;
  let level = 1;
  const account = document.body.dataset.userId;
  const storageKey = account ? `slovo:${account}:volume` : 'slovo:volume';
  try {
    const saved = account ? String(Number(document.body.dataset.volume) / 100) : localStorage.getItem(storageKey);
    if (saved !== null && saved.trim() !== '' && Number.isFinite(Number(saved))) {
      level = Math.max(0, Math.min(1, Number(saved)));
    }
  } catch (_) { /* The control also works without storage. */ }
  let audibleLevel = level || 0.5;
  function display() {
    slider.value = Math.round(level * 100);
    slider.setAttribute('aria-valuetext', level === 0 ? 'Muet' : `${slider.value} %`);
    if (output) output.textContent = `${slider.value} %`;
    slider.style.setProperty('--volume-fill', `${slider.value}%`);
    const control = slider.closest('.volume-control');
    if (control) control.dataset.volumeState = level === 0 ? 'muted' : level < 0.5 ? 'low' : 'high';
    if (mute) {
      mute.setAttribute('aria-pressed', String(level === 0));
      mute.setAttribute('aria-label', level === 0 ? 'Rétablir le son' : 'Couper le son');
      mute.title = level === 0 ? 'Rétablir le son' : 'Couper le son';
    }
  }
  window.slovoVolume = { get: () => level };
  function change(value) {
    level = Math.max(0, Math.min(1, value));
    if (level > 0) audibleLevel = level;
    display();
    try { localStorage.setItem(storageKey, String(level)); } catch (_) { /* Optional persistence. */ }
    window.slovoSavePreferences?.({ volume: Math.round(level * 100) });
    document.dispatchEvent(new CustomEvent('slovo:volume', { detail: level }));
  }
  slider.addEventListener('input', () => change(Number(slider.value) / 100));
  mute?.addEventListener('click', () => change(level === 0 ? audibleLevel : 0));
  display();
})();
