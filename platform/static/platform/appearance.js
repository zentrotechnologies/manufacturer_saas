'use strict';
(() => {
  const key = 'manufacturing.appearance.v1';
  const choices = ['system', 'light', 'dark'];
  const root = document.documentElement;
  const system = window.matchMedia('(prefers-color-scheme: dark)');
  let preference = 'system';
  try { const saved = localStorage.getItem(key); if (choices.includes(saved)) preference = saved; } catch (_) { /* Browsing restrictions must not prevent sign-in. */ }
  let control;
  function apply() {
    root.dataset.appearance = preference;
    root.dataset.theme = preference === 'system' ? (system.matches ? 'dark' : 'light') : preference;
    if (control) {
      control.textContent = `Appearance: ${preference[0].toUpperCase() + preference.slice(1)}`;
      control.title = `Current appearance: ${preference}. Select ${choices[(choices.indexOf(preference) + 1) % choices.length]} appearance.`;
      control.setAttribute('aria-label', control.title);
    }
  }
  apply();
  system.addEventListener('change', () => { if (preference === 'system') apply(); });
  window.addEventListener('storage', event => {
    if (event.key === key || event.key === null) { preference = choices.includes(event.newValue) ? event.newValue : 'system'; apply(); }
  });
  document.addEventListener('DOMContentLoaded', () => {
    const host = document.querySelector('.topbar') || document.querySelector('.login-panel');
    if (!host) return;
    control = document.createElement('button');
    control.type = 'button'; control.id = 'appearance-toggle'; control.className = 'appearance-toggle secondary';
    control.addEventListener('click', () => {
      preference = choices[(choices.indexOf(preference) + 1) % choices.length];
      try { localStorage.setItem(key, preference); } catch (_) { /* Keep the in-page preference when storage is unavailable. */ }
      apply();
    });
    host.append(control); apply();
  });
})();
