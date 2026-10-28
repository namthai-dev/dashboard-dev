# UX/UI Rework — Design

- **Issue:** #13 — Improve the UX/UI experience
- **Date:** 2026-10-28
- **Status:** Approved design, pending implementation plan

## 1. Purpose

Rework the dashboard's user experience so it reads as a professional engineering
tool: a consistent, minimal visual system with light and dark themes; a
navigation model that gives content the full viewport; create flows that do not
occupy the page; a project page that is about the project; and a workspace that
behaves like an editor rather than a form.

The issue's own framing is the acceptance bar: minimalistic, consistent theme,
consistent layout, polish the features engineers use most, optimize space.

## 2. Current state

Measured, not assumed.

| Fact | Evidence |
| --- | --- |
| Styling is one 2,594-line plain-CSS file | `web/src/index.css` |
| No Tailwind, no shadcn, no PostCSS pipeline | `web/package.json:10-32`, `web/webpack.config.js:26-29` |
| 10 design tokens; 88 hard-coded hex/rgba values bypass them | `index.css:1-17`; e.g. banners `:1745-1767`, status badges `:1095-1130` |
| No dark mode of any kind | no `.dark`, no `data-theme`, no `prefers-color-scheme` |
| Sidebar with exactly two links | `components/AppShell.tsx:17-39` |
| Create flows are always-open inline forms | `ProjectsPage.tsx:57-90`, `ProjectDetailPage.tsx:142-175` and `:210-243`, `ModuleDetailPage.tsx:211-266`, `WorkspacePage.tsx:817-864`, `RevisionDetailPage.tsx:371-427` |
| Workspace is a form page, not an editor | `WorkspacePage.tsx` (935 lines); editor is a fixed `min-height: 20rem` box, `index.css:2164-2166` |
| File tree cannot collapse; directories cannot be selected | `components/FileTree.tsx:88-107`, `:131` |
| No notification system anywhere | `README.md:333-334`; inbox is a polled endpoint |
| Verification is `tsc --noEmit` + webpack build only | `web/package.json:5-9` |

## 3. Decisions

| Decision | Choice |
| --- | --- |
| Styling foundation | Tailwind CSS v4 + shadcn/ui, replacing `index.css` incrementally |
| Navigation | Top bar only; the sidebar is deleted |
| Handoff notifications | Bell polls the existing `GET /handoffs?box=inbox`; no new backend |
| Delivery | One branch, one PR, built and verified in ordered steps |
| Breadcrumbs | Owned by the shell, written by pages through a small store |
| Create flows | One shared `CreateDialog`; seven inline forms become dialogs |
| Project page | `?tab=overview|modules`; overview is project metadata plus workspaces |
| Workspace | IDE chrome: activity rail, explorer, editor tabs, bottom console, status bar |
| Theme switching | `.dark` class on `<html>`, localStorage, FOUC guard script |
| Unsupportable features | Omitted or disabled with an explanation; never faked |

## 4. Toolchain

### 4.1 Dependencies

Added to `web/package.json`:

- Runtime: `tailwindcss`, `@tailwindcss/postcss`, `postcss` are build-time;
  `class-variance-authority`, `clsx`, `tailwind-merge`, `lucide-react`, `radix-ui`
  (the unified package the current shadcn components import from), `cn`,
  `@codemirror/theme-one-dark`.
- Dev: `postcss`, `@tailwindcss/postcss`, `postcss-loader`, `tailwindcss`.

Versions are pinned at implementation time to the current stable releases, all
verified to exist in the registry.

### 4.2 Webpack

`webpack.config.js`:

```js
resolve: {
  extensions: [".tsx", ".ts", ".js"],
  alias: { "@": path.resolve(__dirname, "src") },
},
```

```js
{
  test: /\.css$/,
  use: [
    "style-loader",
    { loader: "css-loader", options: { importLoaders: 1 } },
    "postcss-loader",
  ],
},
```

`postcss.config.js` registers only `@tailwindcss/postcss`.

### 4.3 TypeScript

`tsconfig.json` gains `baseUrl: "."` and `paths: { "@/*": ["./src/*"] }`.

This is mandatory, not cosmetic: without `paths`, the shadcn CLI writes files to
a literal `@/components/ui/` directory instead of `src/components/ui/`.

### 4.4 shadcn CLI constraint

The shadcn CLI has no webpack template; its supported templates are
next, vite, react-router, astro, and laravel. It nonetheless works against a
hand-written `components.json`. Two preconditions were established by experiment:

1. Runtime dependencies must already be installed. On npm 11 the CLI's own
   `npm install` fails with `EALLOWSCRIPTS: --allow-scripts is not allowed in
   project-scoped installs`.
2. `tsconfig` `paths` must resolve `@/*`, per §4.3.

`components.json` (exact):

```json
{
  "$schema": "https://ui.shadcn.com/schema.json",
  "style": "new-york",
  "rsc": false,
  "tsx": true,
  "tailwind": {
    "config": "",
    "css": "src/index.css",
    "baseColor": "neutral",
    "cssVariables": true,
    "prefix": ""
  },
  "iconLibrary": "lucide",
  "aliases": {
    "components": "@/components",
    "utils": "@/lib/utils",
    "ui": "@/components/ui",
    "lib": "@/lib",
    "hooks": "@/hooks"
  }
}
```

Components added: `button`, `dialog`, `dropdown-menu`, `popover`, `tabs`,
`tooltip`, `input`, `label`, `textarea`, `select`, `separator`, `badge`,
`scroll-area`, `sheet`, `breadcrumb`, `alert-dialog`, `skeleton`.

## 5. Theme system

### 5.1 Tokens

`index.css` opens with Tailwind and the shadcn token contract:

```css
@import "tailwindcss";
@import "tw-animate-css";

@custom-variant dark (&:is(.dark *));

@theme inline {
  --color-background: var(--background);
  --color-foreground: var(--foreground);
  /* … card, popover, primary, secondary, muted, accent, destructive,
       border, input, ring, chart-1..5 … */
  --radius-lg: var(--radius);
}

:root {
  --background: …; --foreground: …; /* … */
}

.dark {
  --background: …; --foreground: …; /* … */
}
```

The light palette keeps the existing identity: indigo `#4f46e5` primary, `#f7f8fc`
canvas, `#ffffff` surface, `#e4e8f0` border. The dark palette is a neutral
near-black canvas with a lightened indigo primary. `color-scheme` is set in both
blocks so native controls and scrollbars follow.

The 88 hard-coded colors are replaced by tokens, grouped by function: surfaces,
borders, status tones (success/warning/danger/info), and waveform traces. The
waveform uses `chart-1`…`chart-5` so traces stay distinguishable in both themes.

### 5.2 Preflight

Tailwind's preflight resets heading weight to `font-weight: inherit`. Measured on
this app: `.page-header__title` computes `font-weight: 400` with preflight,
`700` without. Six heading classes (`page-header__title`, `panel__title`,
`section-title`, `project-card__name`, `module-card__name`, `dialog__title`) set
`font-size` but never `font-weight`.

Every heading must therefore declare its weight explicitly. This is a required
migration step, verified by measuring computed styles, not by eye.

### 5.3 Switching

- `stores/theme.tsx`: `theme: "light" | "dark" | "system"`, `resolvedTheme`,
  `setTheme`. Persists to `localStorage["asic-flow-theme"]`, subscribes to
  `matchMedia("(prefers-color-scheme: dark)")` when `system`, and toggles the
  `dark` class plus `style.colorScheme` on `<html>`.
- `web/index.html` carries an inline pre-paint script that applies the class
  before first paint, so there is no flash of the wrong theme.
- No `next-themes`: this is not a Next.js app.
- `CodeEditor` gets `@codemirror/theme-one-dark` behind a `Compartment` and
  reconfigures on theme change.

## 6. Shell

### 6.1 Composition

```text
┌───────────────────────────────────────────────────────────────┐
│ ◆ │ Projects / Nova SoC / uart-block   🔔2   ☾   user@x.io  ▾ │  sticky
└───────────────────────────────────────────────────────────────┘
```

- Left: logo mark linking to `/projects`, separator, breadcrumbs.
- Right: handoff bell, theme toggle, user menu (email + sign out).
- `--topbar-h: 3.5rem`; the workspace layout fills `calc(100dvh - var(--topbar-h))`.
- Responsive: wordmark and email hide below 1024px; the trail truncates to the
  last crumb below 768px; the user menu collapses to initials below 480px.

### 6.2 Layout

`AppShell` becomes a column: `TopBar` plus `<main>`. Pages keep their own
padding; the workspace route opts out of it through a single class computed from
`useLocation` (`/^\/workspaces\/[^/]+$/`), so no page needs a negative margin and
no other page changes.

Deleted: `.app-shell__sidebar`, `.app-shell__nav`, `.app-shell__link*`,
`.app-shell__account`, `.app-shell__email`, and their media queries.

### 6.3 Breadcrumbs

`stores/breadcrumbs.tsx` exposes `useBreadcrumbs(crumbs)` for pages and renders
from the shell. The store records `{ pathname, crumbs }` and the shell only uses
the stored trail when `pathname` matches the current location; otherwise it
falls back to a route-derived label. This removes the seven copy-pasted
`page__crumbs` blocks without risking a stale trail after navigation.

## 7. Handoff bell

- Data: `listHandoffs({ box: "inbox" })`. The server already filters to
  `receiver_user_id = me AND status != DRAFT`.
- **Badge count is the number of `SUBMITTED` items** — those need action. Decided
  items appear in the list but are not counted. Display caps at `9+`.
- Polls every 60s, skipping when the tab is hidden, and refreshes immediately on
  visibility change, window focus, and navigation.
- `lib/handoffEvents.ts` provides `notifyHandoffsChanged()`; `HandoffDetailPage`
  calls it after every transition, so the badge updates immediately instead of
  waiting for the next tick.
- Rows resolve module/commit and sender through the same `getRevisions` /
  `getUsers` enrichment `HandoffsPage` already uses, with `Promise.allSettled`
  and graceful fallbacks.
- "View all" links to `/handoffs?status=SUBMITTED` when the count is non-zero.
  The bell never writes URL state, so it cannot fight the handoffs page.
- States: skeleton on first load, empty message, and an error row with Retry. The
  badge is hidden on error rather than showing a stale number.

## 8. Create dialogs

One shared `components/create/CreateDialog.tsx` wraps the shadcn `Dialog` and a
form, and a `useMutation` hook replaces the seven hand-rolled
`submitting`/`try`/`catch` copies.

- Accepts children rather than a field-descriptor table, because the flows differ
  in controls: select, multi-line textarea, and a debounced async lookup. A
  descriptor table would need escape hatches for each.
- Submit is `type="submit"` so Enter works; Cancel is `type="button"`.
- Initial focus goes to the first field. Escape and overlay click are ignored
  while a request is in flight.
- Server messages render verbatim. `services/http.ts:57-66` already flattens
  FastAPI `detail` strings and validation arrays into readable sentences, so
  "Module name already exists" and "Directory not empty" stay accurate.
- `ConfirmDialog` is retained for destructive confirmation; it keeps focusing
  Cancel, which is correct for a destructive action.

Flows, each with its trigger moved into `PageHeader` actions:

| Dialog | Endpoint |
| --- | --- |
| New project | `POST /projects` |
| New module | `POST /projects/{id}/modules` |
| New workspace | `POST /projects/{id}/workspaces` |
| New module revision | `POST /modules/{id}/revisions` |
| New workspace revision | `POST /workspaces/{id}/revisions` |
| New file / folder | `POST /workspaces/{id}/files` |
| Rename file | `PATCH /workspaces/{id}/files/{id}` |
| New handoff | `POST /handoffs` |
| Edit workspace | `PATCH /workspaces/{id}` |

Path validation in the file dialogs mirrors
`api/services/hdl_service/domains/paths.py:40-69`: canonical segments, no `..` or
absolute paths, reserved `project.yaml`, and a known extension for files. The
server remains authoritative.

## 9. Project page

`/projects/:projectId` gains `?tab=overview|modules`, defaulting to overview.

- **Overview** — details (description, owner email resolved through
  `getUsers`, created date, workspace count, module count, last workspace
  update) and the workspace card grid.
- **Modules** — the existing module list, extracted unchanged into
  `components/project/ModulesSection.tsx`.

Modules are not deleted: `/modules/:id` is linked from handoffs and there is no
global module list endpoint, so removing the project's module list would orphan
them.

Metadata is limited to what the payload actually carries. `ProjectResponse` has
only `id`, `name`, `description`, `created_by_user_id`, `created_at`. There is no
project status, no `updated_at`, no aggregate counts endpoint. Workspace cards do
not show file or revision counts, because those exist only on the single
workspace detail response and would cost N requests.

## 10. Workspace IDE

### 10.1 Chrome

```text
┌──────────────── workspace toolbar ─────────────────────────────┐
│ uart-block  top: uart_core   [Save] [New revision] [ZIP] [⚙]  │
├────┬─────────────────┬─────────────────────────────────────────┤
│ E  │ Explorer        │ top.sv × │ tb.sv ● │                      │
│ R  │  filter         ├─────────────────────────────────────────┤
│ J  │  ▾ rtl          │  CodeMirror (fills the height)          │
│    │    ▾ uart       │                                         │
│    │      top.sv     │                                         │
│    ├─────────────────┴─────────────────────────────────────────┤
│    │ bottom console — job output / logs                        │
├────┴───────────────────────────────────────────────────────────┤
│ uart-block · 7 files · rev 3 · SystemVerilog · Ln 42 · Unsaved │
└────────────────────────────────────────────────────────────────┘
```

### 10.2 Activity rail — what is real

| Item | Backing data | Decision |
| --- | --- | --- |
| Explorer | `GET /workspaces/{id}/files` | Real |
| Revisions | `GET /workspaces/{id}/revisions` | Real |
| Jobs | `GET /workspaces/{id}/jobs` | Real; opens the console |
| Settings | `PATCH /workspaces/{id}` | Real; toolbar gear, not a rail item |
| Content search | none — only path filtering | Deferred; the explorer filter is labelled "Filter files" |
| Source control | revisions are snapshots with no diff API | Omitted |
| Problems / Extensions / Debug | no API | Omitted |

### 10.3 Editor

- One tab per open file; dirty and conflict dots; close button; keyboard traversal.
- Exactly one CodeMirror instance is mounted, keyed by the active file, preserving
  today's remount semantics while keeping drafts per tab in a hook.
- Unsaved content survives tab switches because drafts live in a map, not in the
  editor component.
- `CodeEditor` gains full height, a cursor callback for the status bar, and the
  dark theme compartment. The rule that external values must not clobber the
  document while the editor is focused is preserved.

### 10.4 State

| Piece | Where | Why |
| --- | --- | --- |
| Active file | `?file=` | Preserves deep links and back button |
| Open tabs | React state, mirrored to `sessionStorage` | URLs would grow unbounded |
| Drafts, saved content, version, conflict | per-tab map | Today's single draft cannot represent tabs |
| Side panel | `?panel=explorer|revisions|jobs` | Shareable |
| Bottom panel + selected job | `?job=` (presence opens it) | Deep-linkable |
| Explorer width, console height, expanded dirs | `localStorage` | Local preference |
| Workspace, files, revisions, jobs | existing `useApiQuery` | Unchanged |

### 10.5 File tree

Rewritten on the existing pure `buildTree`/`sortNodes`:

- Collapse and expand with `aria-expanded`; expand/collapse all.
- Directories are selectable, which they are not today.
- New file/folder prefilled from the selected directory; rename files only
  (directories are immutable server-side and will be disabled with an
  explanation); delete with the existing confirmation, surfacing "Directory not
  empty".
- File-type icons from `language`; path filter; roving-tabindex keyboard
  navigation.
- Drag-to-move is deferred: files could move via `PATCH`, directories cannot, and
  a half-working drag model is worse than none.

### 10.6 Shortcuts

One capture-phase `keydown` listener, suppressed while a modal is open.

| Shortcut | Action |
| --- | --- |
| `Mod+S` | Save the active tab |
| `Alt+W` | Close the active tab (with confirmation when dirty) |
| `Mod+B` | Toggle the explorer |
| `Mod+J` | Toggle the console |

`Mod+W` is not advertised: browsers reserve it for their own tab and do not
deliver a cancelable event to the page.

## 11. Not supported by the current API

These are omitted or disabled with an explanation. None is simulated.

- Renaming or deleting a project (no `PATCH`/`DELETE` on `/projects`).
- Project status, stage, `updated_at`, or aggregated handoff/job counts.
- Renaming a module (only description and status are accepted); deleting a
  module or a workspace (no endpoints).
- Renaming or moving a directory (`DirectoryImmutable`, 422).
- Per-project or per-workspace handoffs: handoffs reference RTL revisions only,
  and can filter only by box and revision.
- A global job feed across workspaces.
- Content search across files.
- Revision diffs, source control, collaboration, presence.
- Any persisted "read" state for notifications.
- Binary uploads into a workspace.
- Project members, roles, avatars, or display names.

## 12. Verification

There is no frontend test runner, so verification is explicit and repeated:

1. `cd web && npm run lint` (TypeScript `--noEmit`) — clean after every step.
2. `cd web && npm run build` — production build clean after every step.
3. Computed-style checks in a real browser for the preflight regression:
   heading weight must be `700`, input `font-size` `14px`.
4. Manual walkthrough in both themes at 1440, 1024, 768, and 480 widths:
   sign in, projects, create a project, project overview and modules, module
   detail with a revision, workspace (open, edit, save, conflict, create and
   delete files and folders, create a revision, run a job, read the console,
   download ZIP), job page, handoffs, handoff detail, bell count after an
   action, theme persistence across reload, and sign out.

## 13. Risks

- **Preflight regressions.** Mitigated by measuring computed styles rather than
  relying on screenshots, and by declaring heading weights explicitly.
- **Breadcrumb staleness.** Mitigated by the pathname guard in §6.3.
- **Badge staleness.** Mitigated by the change event in §7; the poll alone would
  leave a stale count for up to a minute.
- **Scope.** This touches most of `web/src`. It ships as one PR but is built in
  ordered steps that each compile and remain usable, so any step can be reviewed
  on its own.
- **`useApiQuery` reloads aggressively**, so every polling consumer must render a
  skeleton only while `data === null`, or it will flash on each cycle.
- **No optimistic save.** The version check is the correctness guarantee; a
  conflicting tab must stay "Out of date" until an explicit reload.
