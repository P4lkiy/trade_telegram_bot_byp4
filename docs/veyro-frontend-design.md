# VEYRO Frontend Design

## Scope

The existing Mini App is restyled using the supplied VEYRO logo and design
reference. API contracts, access controls, order rules, and cash-only checkout
remain unchanged. Backend launch work is tracked in
`docs/backend-launch-follow-up.md`.

## Design

- Left-aligned light SVG logo over the storefront collection banner; centered
  brand on product, checkout, settings, access-code, loading, and error screens.
- Local Rubik variable font, graphite text, neutral light surfaces, restrained
  purple actions and selection, and mint availability/success highlights.
  Font files are served with the app, not from Google Fonts.
- Collection banner with the original compressed raster brand background,
  spanning the full viewport, without product photographs, product names or
  prices on Home. Copy and navigation respect Telegram safe areas; compact
  vertical spacing keeps the catalog action accessible in short viewports.
  The banner action opens the separate catalog screen.
- Restyled catalog cards, variant selection, image gallery, cart quantities,
  delivery options, cash payment, orders, settings, and loading indicators.
- Rounded floating bottom navigation with Home, Catalog, Cart and Orders and
  a soft active section. Home is the initial screen after access activation.
- Device and Telegram content safe areas, visible keyboard focus, 44px icon
  targets, responsive typography, and reduced-motion support.
- Search by product and variant names, stock filters, sorting and page loading.
- Swipe gallery and lazy-loaded fullscreen photo viewer with pinch zoom,
  keyboard controls, focus management and translated labels.
- A single close control in the product dialog header; back arrows remain for
  nested settings navigation instead of duplicating product dismissal.
- Light headers on shopping and settings screens; a light logo over the dark
  full-screen cover. The greeting stays on shopping screens, not on Home.
  Telegram panel colors follow the current screen and open dialogs.
- Neutral photo backgrounds, clear prices without decorative card arrows,
  outlined variant selection with a check mark, and pinned purchase controls.
- Short screen/dialog transitions and button feedback, disabled when reduced
  motion is requested. No continuous decorative background animation.

## Components And Data

`src/components/Brand.tsx` renders the original brand asset. Existing view and
sheet components in `src/App.tsx` retain their API integration through `StoreApi`.
The main views are Home, Catalog, Cart, and Orders; Product, Checkout, and Settings
remain dialogs. Existing language and notification preferences are still saved
through the API. New banner copy is translated into Russian, Ukrainian, English,
and German.

Home displays only the original branded banner and catalog navigation, without
products or a popularity ranking. Search, stock filters, sorting and pagination
live in Catalog. Home does not fetch catalog data; visiting Catalog initializes
the cached query. Switching sections preserves catalog search, filters, sorting,
scroll positions, and fetched catalog pages in memory.

The reference's categories and popularity ranking are not available in the
current catalog contract. The design therefore uses the existing product list
instead of displaying invented category filters or rankings.

## Assets

- `services/miniapp/src/assets/veyro-logo.svg`: supplied original logo.
- `services/miniapp/public/veyro-icon.svg`: supplied original application icon.
- `services/miniapp/src/assets/veyro-collection.webp`: generated brand backdrop,
  1536x1024, approximately 31 KB.

The raster backdrop was generated with the built-in ImageGen tool. Prompt:

> Premium studio still life for a VEYRO collection banner: frosted mint glass and
> lavender resin folded geometric planes on a deep plum background, a subtle
> abstract V on the right, clear negative space on the left for HTML copy. No
> lettering, logos, devices, smoking products, books, UI, borders, spheres, or
> decorative orbs. Controlled studio lighting and realistic contact shadows.

## Verification

- TypeScript and Vite production build.
- Oxlint.
- Playwright using isolated mocked API responses, with no backend writes.
- Layout checks at 320, 360, 390, 430, and 1280px widths.
- All four interface languages at 320px width.
- Access code, catalog, product, empty cart, filled cart, checkout, order list,
  settings, language change, and simulated Telegram safe areas.
- The test fixtures use neutral placeholder catalog data. They are injected by
  the browser test only and do not replace live store data.

Screenshots and machine-readable layout results are saved in
`artifacts/veyro-ui/`. Full integration testing against the deployed API and
physical Telegram clients remains part of the launch follow-up.

## Catalog Follow-Up

Search, filtering and sorting currently run in the browser. The existing catalog
API is paginated without a total-count or search contract, so applying filters
loads remaining pages sequentially. The badge reflects loaded matching products,
not a server-supplied total. For a large assortment, add server-side search,
sorting and a total count in a later backend iteration. No backend behavior or
authorization was changed as part of the frontend improvements.

## Resilience And Dialogs

- One checkout key and immutable payload per attempt. Ambiguous network/server
  failures reuse them and temporarily lock cart edits; successful checkout clears
  the attempt. The draft and key survive dialog closure, not a full app reload.
- In-memory contact/address draft with close confirmation. No persistent browser
  storage for contacts or tokens.
- Single-flight session recovery and at most one request replay after 401. Expired
  Telegram initData requires reopening; server freshness checks are unchanged.
- Radix Dialog provides focus containment, background scroll locking, Escape,
  and focus restoration. The fullscreen gallery uses the active dialog as portal
  root so its controls remain accessible.
- Local cart progress/errors, position deletion and pinned checkout summary;
  skeleton loading for catalog, cart, order list and details.
- Existing customer order detail API, paginated history, current order/delivery/
  payment states, and visible-only 15-second refresh. No invented status timeline
  or contact data absent from the customer response.
