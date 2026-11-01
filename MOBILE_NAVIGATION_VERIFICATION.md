# Shared mobile manufacturing navigation

All14 custom workspace shells now load shared navigation.js/navigation.css. Screens that lacked a menu receive one automatically; existing menu controls use the same handler without double toggling. Small-screen sidebars remain available instead of being permanently hidden by the document stylesheet.

The menu has an explicit close control, backdrop dismissal, Escape dismissal, focus restoration, keyboard focus wrapping and aria-expanded/aria-controls state. Closed mobile sidebars are marked hidden and inert. Navigation links preserve their existing tenant/permission routing. Sidebars scroll within the viewport; controls have44px minimum touch targets. Desktop sidebars remain visible and mobile controls stay hidden. Print output excludes navigation controls.

## Evidence — 25 October 2026

- JS syntax and Django checks passed.
- Browser used a390px-wide same-origin iframe to exercise actual viewport media queries. Synthetic preview only allowed same-origin framing; application production frame policy was not changed. Initial frame denial proved the existing protection was active, before the isolated preview setting was adjusted.
- Signed in with a synthetic administrator, opened overview navigation and reached engineering, purchasing, production and shipments in sequence. Verified engineering menu visibility despite previous commercial.css display:none rule, close-button focus, Shift+Tab wrapping to last link and Escape returning focus to the menu toggle. Manufacturing register data remained visible after each transition.
- Desktop engineering sidebar remained visible, mobile menu button hidden. Screenshot mobile-manufacturing-navigation-preview.png shows the390px frame beside neutral unused browser space; it is not a real-device photograph.
- Final small focus-restoration refinement on menu link/button selection passed JS syntax. Earlier browser navigation and Escape/focus checks cover the shared behavior; this final selection-focus path still needs an explicit accessibility acceptance pass.
- QA tabs28/29 closed, preview49359 stopped; independent inspection found no preview process or8001listener. User development servers preserved.

This verifies representative navigation, not every form, horizontal table, device, mobile keyboard, touch gesture or screen-reader combination. Full responsive acceptance remains pending. No backend/schema/tenant permissions were changed; prior249 PostgreSQL tests and four focused backup tests remain separate earlier evidence.
