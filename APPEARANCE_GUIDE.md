# Light, dark and system appearance

Use the **Appearance** button in the workspace header or at the bottom of the sign-in panel. Each click cycles System → Light → Dark → System. System follows the browser/device colour preference. The setting is stored only in this browser; it is not an employee or manufacturer policy and contains no account information. Open tabs synchronize preference changes. If browser storage is unavailable, the current page still switches appearance.

Manufacturer identity, logo and primary action colour remain configured by the manufacturer. Theme changes affect page surfaces, fields, tables, help/error messages and local Select2 dropdowns. No image inversion is used. Appearance styles are screen-only; the control is hidden when printing and existing document print styling is retained.

The shared assets are integrated into all15 custom application shells that use platform/app.css. Implementation: platform/static/platform/appearance.js and appearance.css. The early head script applies the saved preference before page content renders; the button is installed after DOM readiness. No API or schema change is required.

## Verification — 25 October 2026

- JavaScript syntax and Django system checks passed.
- Synthetic browser preview passed System/Light/Dark cycling, branded login, persistence across sign-in/navigation/reload, dark overview cards, report filters, local Select2 options and13-row pagination.
- Browser computed styles confirmed dark body, readable heading accent, guidance surfaces/text and fixed identity-column background. Corrected manufacturer-accent specificity and incremented stylesheet cache version after presentation fixes.
- Screenshots: dark-mode-select2-preview.png and dark-mode-reports-preview.png at workspace root. These contain synthetic records, not manufacturer production data.
- Returned browser preference to its initial System setting, closed QA tab27, stopped preview35520; independent inspection found no preview process or port8001 listener. Existing development servers preserved.
- Previous249-test PostgreSQL result covers unchanged backend behavior; it was not rerun for this presentation-only change. Full mobile/device coverage, every module's long-form dialogs and print output still need visual acceptance. Do not treat representative desktop checks as complete UX acceptance.
