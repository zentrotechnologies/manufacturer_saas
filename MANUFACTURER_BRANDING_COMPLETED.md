# Manufacturer branding and profile update — 23 October 2026

## Completed

- Manufacturer admins and employees see their manufacturer's display name, logo,
  tagline, primary colour, themed sidebar, browser title and workspace footer.
  Zentro remains the identity of platform administration, not the tenant workspace.
- Generic login selects branding after authentication. Dedicated login pages show
  company branding before authentication: /m/barge-cranes/login/ and /m/aircare/login/.
- Branded login verifies active membership in that manufacturer. Signing out from
  a tenant workspace returns to the same branded login page.
- Company profile editor includes display/legal name, industry, website, contact
  email/phone, GSTIN, address, tagline, primary colour and logo, with a live preview.
- Platform admins can configure any manufacturer; manufacturer admins can configure
  only their own company. Employees inherit branding but cannot edit it.
- Logo uploads are available during manufacturer creation/editing and on the company
  profile. Uploads accept decoded PNG/JPEG/WebP images up to 2 MB, 32–4096 pixels
  per side. Files are normalized to PNG with unique names and bounded dimensions.
- SVG, corrupt images, excessive dimensions and invalid size are rejected. Colour
  validation ensures contrast with white button text. Contact/GSTIN/address fields
  have appropriate format/length checks.
- Profile and optional logo are validated together before saving profile changes.
  Old logo files are retained for recovery when a logo is detached or replaced.
- Logo serving exposes only the current branding asset of an active manufacturer;
  no general media directory or private company contact data is exposed publicly.
- Pagination and Select2 remain on existing tables/dropdowns. Employee empty-state
  text no longer asks employees to create records they cannot create.

## Configuration action

Upload each manufacturer's official logo and fill in its actual legal/contact
details. Existing accounts and membership assignments have not been changed.
Until a logo is uploaded, the company initial is shown as a fallback.

Manufacturer Admin: Company profile → complete details/upload logo → Save.
Zentro Super Admin: Manufacturers → Branding, or Company profile → manufacturer selector.
Share the dedicated company login link shown in the profile editor with employees.

## Validation and deployment

47 PostgreSQL tests pass, including 10 branding/upload tests and the existing
JWT/permission/RLS tests. Browser checks verified branded admin and employee
workspaces, profile saves, branded sign-out and role-appropriate navigation using
isolated test data. The preview image uses sample colours/tagline, not an assertion
of either company's official brand guidelines.

Applied core.0004_manufacturer_address_manufacturer_brand_tagline_and_more after
a backup at platform/backups/before_branding_20261023_033948/.
Runtime database role and tenant isolation remain unchanged. Logo files are stored
under platform/media/manufacturer_logos; include media in future backup procedures.

Restart the development server and hard-refresh to load the updated frontend.
This completes the branding/profile scope. Full business documents, OTP/recovery,
subscriptions and the other planned ERP workflows remain separate development work.
