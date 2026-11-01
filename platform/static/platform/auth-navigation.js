/* Build a local sign-in link; the server independently validates its return page. */
'use strict';
window.manufacturerSignInURL = function(slug) {
  const base = typeof slug === 'string' && /^[a-zA-Z0-9_-]{1,50}$/.test(slug)
    ? `/m/${encodeURIComponent(slug)}/login/` : '/accounts/login/';
  const target = location.pathname + location.search + location.hash;
  return target && target.length <= 2048 ? base + '?next=' + encodeURIComponent(target) : base;
};
