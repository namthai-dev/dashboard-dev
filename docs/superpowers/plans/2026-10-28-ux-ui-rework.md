# UX/UI Rework Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver issue #13: a consistent minimal design system with light and dark themes, a top-bar shell, a handoff notification bell, modal create flows, a refocused project page, and a VSCode-like workspace.

**Architecture:** Tailwind CSS v4 and shadcn/ui replace the single plain-CSS file incrementally. The shell becomes a sticky top bar owning breadcrumbs; pages write their trail through a small store. All create flows move into one shared dialog plus a mutation hook. The workspace is decomposed into an activity rail, explorer, editor tabs, a job console, and a status bar, driven by URL parameters for shareable state and local storage for layout preferences.

**Tech Stack:** React 19, TypeScript (strict), react-router-dom 7, webpack 5 (esbuild-loader), Tailwind CSS v4 (`@tailwindcss/postcss`), shadcn/ui (Radix), CodeMirror 6, lucide-react.

**Spec:** `docs/superpowers/specs/2026-10-28-ux-ui-rework-design.md`

## Global Constraints

- All frontend commands run from `web/`: `npm run lint` (`tsc --noEmit`) and `npm run build`.
- No backend files change. No service function signatures change.
- No new API calls are invented; every affordance maps to an endpoint that exists.
- Tailwind preflight requires every heading class to declare `font-weight` explicitly.
- `@/*` must resolve to `web/src/*` in both `tsconfig.json` and webpack `resolve.alias`.
- shadcn components are added only after `components.json` exists and runtime deps are installed.
- `ConfirmDialog` (native `<dialog>`) stays the destructive-action pattern and keeps focusing Cancel.
- Never add optimistic file saves; a 409 leaves the tab "Out of date" until an explicit reload.
- Every task ends with `npm run lint` and `npm run build` passing.
- Every task ends with a commit.

## Review Focus

These are the failure modes most likely to escape a happy-path check. Each has a named verification below.

1. **Preflight silently un-bolds headings.** Measured today: `font-weight` computes `400` with preflight, `700` without. Verified in Task 2 by reading computed styles.
2. **A stale breadcrumb trail after navigation.** Verified in Task 5 by navigating from a workspace to Projects and back.
3. **A notification badge that lies.** After accepting a handoff the count must drop immediately, not after a poll. Verified in Task 6.
4. **A dialog that double-submits.** Enter plus a slow request must create one record, not two. Verified in Task 7.
5. **A tab that silently loses an edit.** Switching tabs and back must restore the draft; closing a dirty tab must confirm. Verified in Task 12.

---

### Task 1: Tailwind and shadcn toolchain

**Files:**
- Modify: `web/package.json`
- Modify: `web/webpack.config.js`
- Modify: `web/tsconfig.json`
- Create: `web/postcss.config.js`
- Create: `web/components.json`

- [x] **Step 1: Install the build dependencies**

Run from `web/`:

```bash
npm install --save-dev tailwindcss@4.3.3 @tailwindcss/postcss@4.3.3 postcss@8.5.32 postcss-loader@8.2.1
npm install class-variance-authority@0.7.1 clsx@2.1.1 tailwind-merge@3.7.0 cn@0.2.4 radix-ui@1.8.1 lucide-react@1.62.0 tw-animate-css@1.4.0
```

These exact versions were resolved from the registry and the dependency set was proven to compile in a scratch copy of this app.

- [x] **Step 2: Add the PostCSS config**

Create `web/postcss.config.js`:

```js
module.exports = {
  plugins: {
    "@tailwindcss/postcss": {},
  },
};
```

- [x] **Step 3: Wire `postcss-loader` and the `@` alias**

In `web/webpack.config.js`, replace the CSS rule:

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

and add the alias:

```js
  resolve: {
    extensions: [".tsx", ".ts", ".js"],
    alias: { "@": path.resolve(__dirname, "src") },
  },
```

`importLoaders: 1` is required so `@import` inside CSS is resolved through PostCSS rather than left to `css-loader`.

- [x] **Step 4: Add the TypeScript path mapping**

In `web/tsconfig.json` `compilerOptions`, add:

```json
    "paths": { "@/*": ["./src/*"] }
```

Do **not** add `baseUrl`: TypeScript 7 removed it and `tsc` fails with
`TS5102: Option 'baseUrl' has been removed`. Paths without `baseUrl` resolve
relative to the tsconfig directory, which is what the shadcn CLI needs.

Without this mapping the shadcn CLI writes to a literal `@/` directory. This was
observed directly.

- [x] **Step 5: Create `components.json`**

Create `web/components.json` exactly as specified in the design, §4.4, with `"css": "src/index.css"`.

- [x] **Step 6: Verify the toolchain before adding components**

Add `@import "tailwindcss";` as the first line of `web/src/index.css`, then run:

```bash
npm run lint && npm run build
```

Expected: both pass. Do not proceed until this is green.

- [x] **Step 7: Commit**

```bash
git add web/package.json web/package-lock.json web/webpack.config.js web/tsconfig.json web/postcss.config.js web/components.json
git commit -m "build(web): add Tailwind v4 and shadcn toolchain"
```

---

### Task 2: Theme tokens, dark mode, and the preflight fix

**Files:**
- Modify: `web/src/index.css`
- Create: `web/src/stores/theme.tsx`
- Create: `web/src/components/shell/ThemeToggle.tsx`
- Modify: `web/index.html`
- Modify: `web/src/App.tsx`

- [x] **Step 1: Add the token contract and dark palette**

At the top of `web/src/index.css`, replace the `@import "tailwindcss";` line with the Tailwind import, `@import "tw-animate-css";`, `@custom-variant dark (&:is(.dark *));`, an `@theme inline` block mapping the shadcn color names, a `:root` block with the light palette, and a `.dark` block.

Light keeps the current identity: primary `#4f46e5`, canvas `#f7f8fc`, surface `#ffffff`, border `#e4e8f0`, foreground `#0b1220`, muted-foreground `#5a6477`. Dark uses a near-black canvas, a slightly raised surface, a lightened indigo primary, and translucent white borders. Both blocks set `color-scheme`.

Keep the existing `--ink`, `--surface`, `--canvas`, `--line`, `--muted`, `--accent`, `--accent-2` names as aliases of the new tokens for this task, so the 2,594 lines of existing CSS keep working while the theme flips. Removing those aliases is Task 3's job.

- [x] **Step 2: Replace the 88 hard-coded colors with tokens**

Group by function and replace each hard-coded hex/rgba:

- Status badge tones (`index.css` ~`:1095-1130`) → success/warning/danger/info token pairs.
- Banners (`:1745-1767`) → the same tone tokens.
- `.form-error` (`:748-755`), `.skeleton` (`:1794`), `.schematic-view__image` background (`:2580`), `.waveform__cursor-line` (`:2482`), card hover borders (`#cdd5e3`, four sites) → nearest token.
- Marketing gradients (`.cta__inner` `:423`, `.auth__aside` `:558`) may keep literal gradients; they are brand surfaces on a fixed light-only marketing page.
- Waveform traces → `--chart-1`…`--chart-5`.

Every replacement must keep both themes legible. If a color has no sensible token, add one rather than inlining a dark variant.

- [x] **Step 3: Fix the preflight heading regression**

Tailwind's preflight resets heading weight to `inherit`. The following classes set `font-size` without declaring weight, and must each gain an explicit `font-weight: 700` (or the intended value):

`.page-header__title`, `.panel__title`, `.section-title`, `.project-card__name`, `.module-card__name`, `.dialog__title`, `.card__title`.

Also check the element-based selectors that preflight touches: `.section__header h2`, `.flow-card h3`, `.feature-card h3`, `.cta h2`, `.auth__pitch h2`, `.auth-card h1`. These set `font-size` but not weight; give each an explicit weight.

> **Done during Task 1.** Importing Tailwind there introduced this regression and
> left the branch visually broken, so it was fixed immediately. Verify it stayed
> fixed instead of redoing it.

- [x] **Step 4: Build the theme store**

Create `web/src/stores/theme.tsx` with a `ThemeProvider` and `useTheme`:

- State: `theme: "light" | "dark" | "system"`, derived `resolvedTheme`.
- Reads and writes `localStorage["asic-flow-theme"]`.
- Subscribes to `matchMedia("(prefers-color-scheme: dark)")` while `system`.
- Applies `document.documentElement.classList.toggle("dark", resolved === "dark")` and `document.documentElement.style.colorScheme = resolved`.
- Throws from `useTheme` when used outside the provider, matching `stores/auth.tsx:115-123`.

- [x] **Step 5: Add the FOUC guard**

In `web/index.html`, before the `<div id="root">`, add an inline script that reads the stored theme (falling back to `matchMedia`) and sets the `dark` class and `color-scheme` on `<html>`. It must run before the bundle, so there is no flash of the wrong theme.

- [x] **Step 6: Mount the provider and add the toggle**

Mount `ThemeProvider` in `web/src/App.tsx` outside `AuthProvider`.

Create `web/src/components/shell/ThemeToggle.tsx`: a shadcn `Button` with `variant="ghost"` and `size="icon"`, wrapping a `Tooltip`, showing a sun when the resolved theme is dark and a moon when light, with `aria-label` describing the action.

For this task, render the toggle temporarily inside `AppShell`'s sidebar so it is reachable; Task 4 moves it into the top bar.

- [x] **Step 7: Verify by measurement, not by eye**

```bash
npm run lint && npm run build
```

Then, with the app running, measure computed styles in the browser:

- `.page-header__title` → `font-weight: 700`
- `.field input` → `font-size: 14px`
- Toggling the theme changes `--background` on `<html>` and `document.documentElement.style.colorScheme`.
- Reloading preserves the choice.
- No flash of light theme on reload while dark is stored.

- [x] **Step 8: Commit**

```bash
git commit -am "feat(web): add theme tokens and light/dark mode"
```

---

### Task 3: Retire the legacy CSS that the new system replaces

**Files:**
- Modify: `web/src/index.css`

- [x] **Step 1: Delete the aliases and the reset duplication**

Remove `--ink`/`--surface`/`--canvas`/`--line`/`--muted`/`--accent`/`--accent-2` if every consumer has been migrated to the new token names. If any remain, migrate the consumer first and delete the alias in the same commit.

- [x] **Step 2: Delete dead rules**

Delete rules with no JSX consumers. Confirm each with a grep before removing. Known dead: `.skeleton`, `.skeleton--title`, `.skeleton--line` (`index.css:1792-1806`).

- [x] **Step 3: Verify and commit**

```bash
npm run lint && npm run build
```

Walk the nine authorized routes in both themes; anything visually wrong indicates a rule deleted while still in use.

```bash
git commit -am "refactor(web): remove superseded CSS"
```

---

### Task 4: Top bar shell

**Files:**
- Create: `web/src/components/shell/TopBar.tsx`
- Create: `web/src/components/shell/UserMenu.tsx`
- Modify: `web/src/components/AppShell.tsx`
- Modify: `web/src/components/Logo.tsx`
- Modify: `web/src/index.css`

- [x] **Step 1: Add shadcn components for the shell**

```bash
npx shadcn@4.23.0 add dropdown-menu tooltip separator breadcrumb
```

If the CLI fails, install its runtime dependencies first (Task 1, Step 1 already covers them) and re-run.

- [x] **Step 2: Give `Logo` a destination prop**

Add an optional `to` prop to `web/src/components/Logo.tsx`, defaulting to `/` so `NavBar.tsx:12` is unaffected. The shell passes `/projects`, because inside the app the logo must mean "dashboard", not "marketing home".

- [x] **Step 3: Build `UserMenu`**

`web/src/components/shell/UserMenu.tsx`: shadcn `DropdownMenu` with the email as `DropdownMenuLabel` (truncated, with `title`), a separator, and a "Sign out" item calling `useAuth().signOut()`. No profile features — users expose only `id` and `email`.

- [x] **Step 4: Build `TopBar`**

Layout: logo mark → `Separator` → breadcrumb slot (a placeholder for this task) on the left; a slot for the bell (empty for now), `ThemeToggle`, and `UserMenu` on the right. Sticky at `top: 0`, `z-index: 40`, blurred translucent background, bottom border, height `--topbar-h: 3.5rem`.

Responsive: hide the wordmark and the email below 1024px; show only the last crumb below 768px; collapse the user menu to initials below 480px. Use CSS media queries, not a JS breakpoint hook.

- [x] **Step 5: Rewrite `AppShell`**

`AppShell` becomes a column: `TopBar` plus `<main>`. Delete the sidebar markup, and move `ThemeToggle` here from its temporary spot.

Add the full-bleed rule: compute `fullBleed` from `useLocation()` with `/^\/workspaces\/[^/]+$/` and apply `app-shell__main--full` (no padding, `display: flex`) only for that route.

- [x] **Step 6: Delete the sidebar CSS**

Remove `.app-shell__sidebar`, `.app-shell__nav`, `.app-shell__link`, `.app-shell__link--active`, `.app-shell__link:hover`, `.app-shell__account`, `.app-shell__email`, and the `@media (max-width: 900px)` block that restyles them (`index.css:800-854`, `:1855-1888`).

- [x] **Step 7: Verify and commit**

```bash
npm run lint && npm run build
```

Every protected route must render with the top bar; the workspace route must be full-bleed with its old internal layout intact; sign out must still work; the marketing page must be unchanged.

```bash
git commit -am "feat(web): replace sidebar with top bar shell"
```

---

### Task 5: Breadcrumbs owned by the shell

**Files:**
- Create: `web/src/stores/breadcrumbs.tsx`
- Create: `web/src/components/shell/AppBreadcrumbs.tsx`
- Modify: `web/src/components/shell/TopBar.tsx`
- Modify: `web/src/pages/ProjectsPage.tsx`
- Modify: `web/src/pages/ProjectDetailPage.tsx`
- Modify: `web/src/pages/ModuleDetailPage.tsx`
- Modify: `web/src/pages/RevisionDetailPage.tsx`
- Modify: `web/src/pages/RevisionPage.tsx`
- Modify: `web/src/pages/JobPage.tsx`
- Modify: `web/src/pages/HandoffDetailPage.tsx`
- Modify: `web/src/pages/HandoffsPage.tsx`
- Modify: `web/src/pages/WorkspacePage.tsx`

- [x] **Step 1: Build the store**

`web/src/stores/breadcrumbs.tsx`:

```ts
export interface Crumb { label: string; to?: string }
export function useBreadcrumbs(crumbs: Crumb[]): void;
```

The provider stores `{ pathname, crumbs }`. `useBreadcrumbs` writes it in an effect keyed on the serialized crumbs.

- [x] **Step 2: Build the renderer with the staleness guard**

`web/src/components/shell/AppBreadcrumbs.tsx` renders the stored trail **only when `stored.pathname === location.pathname`**; otherwise it renders a route-derived fallback label (Projects / Handoffs / Workspace / Module / Job). This is what prevents a stale trail, so do not skip it.

- [x] **Step 3: Wire it into the top bar**

Replace the placeholder slot from Task 4.

- [x] **Step 4: Migrate the pages one at a time**

For each page in the file list, call `useBreadcrumbs` with the same data it already has, then delete its `<nav className="page__crumbs">` block. Current sites: `ProjectDetailPage.tsx:131-135`, `WorkspacePage.tsx:692-698`, `ModuleDetailPage.tsx:157-163`, `RevisionDetailPage.tsx:237-247`, `RevisionPage.tsx:136-144`, `JobPage.tsx:213-227`, `HandoffDetailPage.tsx:259-279`. `HandoffsPage` and `ProjectsPage` have none today; give each a single crumb.

- [x] **Step 5: Verify and commit**

```bash
npm run lint && npm run build
```

Trails must be correct on every route, and navigating from a workspace back to Projects must immediately show "Projects" alone — not the workspace's trail.

```bash
git commit -am "feat(web): move breadcrumbs into the app shell"
```

---

### Task 6: Handoff notification bell

**Files:**
- Create: `web/src/lib/handoffEvents.ts`
- Create: `web/src/hooks/useHandoffInbox.ts`
- Create: `web/src/components/shell/HandoffBell.tsx`
- Modify: `web/src/lib/format.ts`
- Modify: `web/src/components/shell/TopBar.tsx`
- Modify: `web/src/pages/HandoffDetailPage.tsx`

- [x] **Step 1: Add the change event**

`web/src/lib/handoffEvents.ts` exports `notifyHandoffsChanged()` (dispatch a window event) and `onHandoffsChanged(callback)` (subscribe, return an unsubscribe).

- [x] **Step 2: Add relative time**

Add `formatRelativeTime(value: string): string` to `web/src/lib/format.ts` using `Intl.RelativeTimeFormat`.

- [x] **Step 3: Build the inbox hook**

`web/src/hooks/useHandoffInbox.ts`, on top of `useApiQuery`:

- Fetch `listHandoffs({ box: "inbox" })`.
- Enrich the newest five with `getRevisions` and `getUsers` via `Promise.allSettled`; fall back to "Revision" and the UUID prefix on failure.
- Expose `pendingCount` = items with `status === "SUBMITTED"`, capped at display time to `9+`.
- Poll every 60s, skipping when `document.hidden`; refresh immediately on visibility change, window focus, location change, and `handoffs:changed`.
- Render skeletons only when `data === null`, because `useApiQuery` flips `loading` on every reload.

- [x] **Step 4: Build the bell**

`web/src/components/shell/HandoffBell.tsx`: a ghost icon button with a `Badge` and an accessible name that includes the count (`aria-label={"Handoffs, N needing action"}`), opening a shadcn `Popover`.

Panel contents: a header with "Handoffs" and a "View all" link (`/handoffs?status=SUBMITTED` when the count is non-zero, else `/handoffs`); up to five rows with `StatusBadge`, "module · commit", sender email, and relative time, each navigating to `/handoffs/:id` and closing the popover; and footer states for loading, empty, and error-with-Retry. Hide the badge on error rather than showing a stale number.

The bell must never write URL state, so it cannot fight the handoffs page's inbox/sent tabs.

- [x] **Step 5: Emit the change event after transitions**

In `web/src/pages/HandoffDetailPage.tsx`, call `notifyHandoffsChanged()` after every successful submit, accept, reject, or cancel. The action helper (`perform()`, ~`:93-130`) is the single place.

- [x] **Step 6: Verify and commit**

```bash
npm run lint && npm run build
```

Check: the badge counts only `SUBMITTED`; a row opens the handoff; "View all" honors the filter; accepting a handoff drops the count immediately without waiting for the poll; an API failure hides the badge and offers Retry.

```bash
git commit -am "feat(web): add handoff notification bell"
```

---

### Task 7: Mutation hook and the shared create dialog

**Files:**
- Create: `web/src/hooks/useMutation.ts`
- Create: `web/src/components/create/CreateDialog.tsx`
- Create: `web/src/components/create/NewProjectDialog.tsx`
- Modify: `web/src/pages/ProjectsPage.tsx`

- [x] **Step 1: Build `useMutation`**

`web/src/hooks/useMutation.ts`:

```ts
type MutationResult<T> = { ok: true; value: T } | { ok: false; error: string };
export function useMutation<Args extends unknown[], T>(
  action: (...args: Args) => Promise<T>,
): { run: (...args: Args) => Promise<MutationResult<T>>; pending: boolean; reset: () => void };
```

Normalize errors to `cause instanceof Error ? cause.message : "Something went wrong"`, matching the existing catch blocks. Keep only the latest generation. Never throw; callers branch on `result.ok`.

- [x] **Step 2: Build `CreateDialog`**

`web/src/components/create/CreateDialog.tsx` wraps shadcn `Dialog` with a `<form>`:

- Props: `open`, `onOpenChange`, `title`, `description`, `submitLabel`, `pending`, `error`, `submitDisabled`, `onSubmit`, `children`.
- Cancel is `type="button"`; submit is `type="submit"` so Enter works.
- Focus the first field on open (`onOpenAutoFocus`).
- Ignore Escape and overlay clicks while `pending`.
- Render `error` in a `role="alert"` paragraph styled like `.form-error`.
- Set `aria-busy` and swap the submit label while pending.

Accept children rather than a field-descriptor array: the flows include a select, a multi-line textarea, and a debounced async lookup, so a descriptor table would need escape hatches.

- [x] **Step 3: Convert the projects page**

Create `NewProjectDialog.tsx`: name (required, trimmed, ≤200) and description (≤2000), calling `createProject`. Remove the always-open panel (`ProjectsPage.tsx:57-90`) and move the trigger into `PageHeader` actions as a primary "New project" button. Refresh the list on success.

- [x] **Step 4: Verify and commit**

```bash
npm run lint && npm run build
```

Check: the list is above the fold on load; the dialog opens with focus in the name field; Enter submits once (not twice) even on a slow response; a duplicate name surfaces the server's message; Escape is blocked mid-flight; the new project appears without a manual reload.

```bash
git commit -am "feat(web): add modal create flow for projects"
```

---

### Task 8: Convert the remaining create flows to dialogs

**Files:**
- Create: `web/src/components/create/NewModuleDialog.tsx`
- Create: `web/src/components/create/NewWorkspaceDialog.tsx`
- Create: `web/src/components/create/NewModuleRevisionDialog.tsx`
- Create: `web/src/components/create/NewWorkspaceRevisionDialog.tsx`
- Create: `web/src/components/create/NewHandoffDialog.tsx`
- Create: `web/src/components/create/EditWorkspaceDialog.tsx`
- Modify: `web/src/pages/ProjectDetailPage.tsx`
- Modify: `web/src/pages/ModuleDetailPage.tsx`
- Modify: `web/src/pages/RevisionDetailPage.tsx`
- Modify: `web/src/pages/WorkspacePage.tsx`
- Modify: `web/src/index.css`

- [x] **Step 1: Module and workspace creation**

`NewModuleDialog` (name, description) and `NewWorkspaceDialog` (name, description) move into `ProjectDetailPage`'s `PageHeader` actions, replacing `:142-175` and `:210-243`.

- [x] **Step 2: Module revision**

`NewModuleRevisionDialog`: commit ID (required), branch (required), source files (textarea, one per line), notes (optional). Replace `ModuleDetailPage.tsx:211-266` and add the trigger to that page's header alongside Archive/Restore.

- [x] **Step 3: Workspace revision**

`NewWorkspaceRevisionDialog`: optional message. This replaces the direct "Create revision" button in `WorkspacePage.tsx:713-721` so a message can be supplied.

- [x] **Step 4: Handoff**

`NewHandoffDialog`: receiver email with the 500ms debounced lookup moved verbatim from `RevisionDetailPage.tsx:82-134` (idle/loading/found/missing/error states, self-send rejected), plus an optional note (≤2000). Replace `:371-427`; gate the header trigger on `status === "SEALED"`.

- [x] **Step 5: Workspace settings**

`EditWorkspaceDialog`: name, description, top module, simulation top module. Mirror the server's identifier rule `^[A-Za-z_][A-Za-z0-9_$]*$` for the two module fields. Replace the settings panel (`WorkspacePage.tsx:728-792`) with a gear in the workspace toolbar (the toolbar arrives in Task 10; until then keep the trigger in the page header).

- [x] **Step 6: Delete the dead form CSS**

Remove `.inline-form`, `.revision-form`, `.handoff-form`, `.file-create-form`, `.settings-form` and their responsive overrides once no JSX references them.

- [x] **Step 7: Verify and commit**

```bash
npm run lint && npm run build
```

For each flow: validation messages appear inline, a 409 duplicate surfaces the server text, focus lands in the first field, and pending state disables both buttons.

```bash
git commit -am "feat(web): convert remaining create flows to dialogs"
```

---

### Task 9: Project page refocus

**Files:**
- Create: `web/src/components/project/ProjectOverview.tsx`
- Create: `web/src/components/project/ModulesSection.tsx`
- Modify: `web/src/pages/ProjectDetailPage.tsx`

- [x] **Step 1: Extract the module list**

Move the existing markup (`ProjectDetailPage.tsx:177-208`) unchanged into `components/project/ModulesSection.tsx`.

- [x] **Step 2: Build the overview**

`components/project/ProjectOverview.tsx`: a details panel (description, owner email resolved through `getUsers([created_by_user_id])` with a UUID fallback, created date, workspace count, module count, last workspace update from `max(workspace.updated_at)`) plus the workspace card grid from `:245-274`.

Do not add project status, stage, `updated_at`, or handoff/job counts: the payload has none of them.

Workspace cards must not show file or revision counts; those exist only on the single-workspace detail response and would cost one request per card.

- [x] **Step 3: Add the tabs**

Add `?tab=overview|modules` via `useSearchParams`, defaulting to overview. Keep the header actions from Tasks 7 and 8.

- [x] **Step 4: Verify and commit**

```bash
npm run lint && npm run build
```

The default view shows metadata and workspaces only; Modules is one click away and deep-linkable; counts match reality; the owner email resolves or falls back cleanly.

```bash
git commit -am "feat(web): refocus the project page on metadata and workspaces"
```

---

### Task 10: Workspace IDE shell

**Files:**
- Create: `web/src/components/workspace/WorkspaceToolbar.tsx`
- Create: `web/src/components/workspace/WorkspaceActivityBar.tsx`
- Create: `web/src/components/workspace/RevisionsPanel.tsx`
- Create: `web/src/components/workspace/JobsPanel.tsx`
- Create: `web/src/components/workspace/WorkspaceStatusBar.tsx`
- Modify: `web/src/pages/WorkspacePage.tsx`
- Modify: `web/src/components/CodeEditor.tsx`
- Modify: `web/src/index.css`

- [x] **Step 1: Make the editor fill its container**

In `web/src/components/CodeEditor.tsx`, replace `minHeight: "20rem"` with `height: "100%"` and accept a `className` passthrough. The existing `.cm-scroller { overflow: auto }` stays.

- [x] **Step 2: Add the dark editor theme and a cursor callback**

Add `@codemirror/theme-one-dark`. Apply it through a `Compartment` reconfigured on theme change; pass the resolved theme as a prop. Add `onCursorChange?: (line, column) => void`, emitted from the existing update listener via `update.state.selection.main.head`. Keep the rule that external values never overwrite the document while the editor is focused.

- [x] **Step 3: Build the toolbars and panels**

- `WorkspaceToolbar`: workspace name, a top-module badge, and Save / New revision / Download ZIP / Settings.
- `WorkspaceActivityBar`: a 44px rail with Explorer, Revisions, and Jobs. No File Search, Source Control, Problems, Extensions, or Debug — the data does not exist.
- `RevisionsPanel` and `JobsPanel`: the existing lists (`WorkspacePage.tsx:620-687`) moved out, driven by `?panel=explorer|revisions|jobs`.
- `WorkspaceStatusBar`: workspace name, file count, latest revision, top module, language, cursor position, save state, and a running-job count that opens the console.

- [x] **Step 4: Rebuild the page layout**

`WorkspacePage` becomes orchestration plus the grid from the design, §10.1, with a single-file editor. State moves from `?tab=` to `?panel=`; keep `?file=`.

The page keeps its `useApiQuery` call and all existing data.

- [x] **Step 5: Verify and commit**

```bash
npm run lint && npm run build
```

The workspace fills the viewport under the top bar; revisions and jobs are reachable; ZIP download, settings, and revision creation still work; the dark theme restyles the editor; the cursor position tracks.

```bash
git commit -am "feat(web): give the workspace an IDE layout"
```

---

### Task 11: The job console

**Files:**
- Create: `web/src/components/workspace/WorkspaceJobPanel.tsx`
- Modify: `web/src/pages/WorkspacePage.tsx`

- [x] **Step 1: Build the console**

`WorkspaceJobPanel`: header with the job type, `StatusBadge`, revision number, elapsed time, "Open full page" (to `/jobs/:id`), and a close button; body with the command block and each LOG artifact's text.

Load through the same path as `JobPage.tsx:40-62` (`getJob`, then `downloadArtifact` for `kind === "LOG"`). Poll every 2s while the status is `QUEUED` or `RUNNING`, matching `JobPage.tsx:31, 81-89`.

- [x] **Step 2: Drive it from `?job=`**

Presence of the parameter opens the console; closing it deletes the parameter.

- [x] **Step 3: Verify and commit**

```bash
npm run lint && npm run build
```

Queue a job from a revision, then confirm the console updates through `QUEUED` → `RUNNING` → `SUCCEEDED` or `FAILED`, the log appears, and the parameter round-trips on reload.

```bash
git commit -am "feat(web): add a job console to the workspace"
```

---

### Task 12: Editor tabs

**Files:**
- Create: `web/src/hooks/useWorkspaceTabs.ts`
- Create: `web/src/components/workspace/EditorTabs.tsx`
- Create: `web/src/components/workspace/EditorPane.tsx`
- Modify: `web/src/pages/WorkspacePage.tsx`

- [x] **Step 1: Build the tab hook**

`useWorkspaceTabs` returns `{ tabs, activeTab, dirtyIds, open, activate, close, updateContent, save, reload, markConflict }`. It holds a per-tab record of content, saved content, version, and conflict — the current single `draft` (`WorkspacePage.tsx:128-137`) cannot represent tabs.

Carry over the save semantics exactly from `WorkspacePage.tsx:370-449`: skip when clean or already saving; update the file list entry on success; discard a result if the tab closed mid-flight; on 409 mark that tab conflicted with "This file changed elsewhere. Reload to see the latest version."

Mirror the open-tab list to `sessionStorage["ws:{id}:tabs"]`.

- [x] **Step 2: Build the tab strip**

`EditorTabs`: one tab per open file, label = basename, dirty dot, conflict dot, close button, horizontal scroll, keyboard traversal (Left/Right, Enter, Backspace).

- [x] **Step 3: Build the editor pane**

`EditorPane`: mounts exactly one `CodeEditor` keyed by the active file — preserving today's remount semantics — plus the conflict banner scoped to the active tab, an empty state when nothing is open, and a folder state when a directory is selected.

- [x] **Step 4: Reconcile with the URL**

On mount and whenever `?file=` changes, open that file if it is not already a tab. Closing the last tab deletes the parameter. Deleting a file closes its tab.

- [x] **Step 5: Confirm before discarding**

Generalize the existing discard confirmation (`WorkspacePage.tsx:902-913`) from one `pendingFile` to a `pendingCloseId`.

- [x] **Step 6: Verify and commit**

```bash
npm run lint && npm run build
```

Check: switching tabs and back restores the draft; closing a dirty tab confirms; a 409 marks only that tab; deleting the open file closes its tab; reload restores the tab set; the single-file deep link still works.

```bash
git commit -am "feat(web): add editor tabs to the workspace"
```

---

### Task 13: File explorer rewrite

**Files:**
- Create: `web/src/components/workspace/FileTree.tsx`
- Create: `web/src/components/workspace/WorkspaceExplorer.tsx`
- Create: `web/src/components/create/NewEntryDialog.tsx`
- Create: `web/src/components/create/RenameEntryDialog.tsx`
- Delete: `web/src/components/FileTree.tsx`
- Modify: `web/src/pages/WorkspacePage.tsx`

- [x] **Step 1: Port the tree builder**

Reuse `buildTree` and `sortNodes` from the current `FileTree.tsx:20-67` verbatim; they already handle implicit parent directories, which matters because the backend auto-creates parent rows.

- [x] **Step 2: Make the tree interactive**

Add collapse/expand with `aria-expanded`; directory selection (currently impossible — `onSelect` only fires when a node has a backing file); file-type icons from `language`; a path filter labelled "Filter files"; and roving-tabindex keyboard navigation.

- [x] **Step 3: Add create and rename dialogs**

`NewEntryDialog` (kind segmented File/Folder, path, content for files) and `RenameEntryDialog` (path only). Validate paths against the server rules: canonical segments, no `..` or absolute paths, reserved `project.yaml`, and a known extension for files.

Rename stays disabled for directories — they are immutable server-side and return 422 — with a tooltip explaining why.

- [x] **Step 4: Wire the explorer**

`WorkspaceExplorer` holds the panel header, the filter, the create buttons, and the tree. Persist the explorer width and the expanded set to `localStorage` (`ws:{id}:*`). Prefill new paths from the selected directory.

Drag-to-move is **not** implemented: files could move via `PATCH` but directories cannot, and a half-working drag model is worse than none.

- [x] **Step 5: Verify and commit**

```bash
npm run lint && npm run build
```

Check: folders collapse and stay collapsed across reload; a directory can be selected and shows its own pane; creating inside a folder prefills the path; renaming is disabled for folders with an explanation; deleting a non-empty folder surfaces "Directory not empty"; keyboard navigation works.

```bash
git commit -am "feat(web): rewrite the workspace file explorer"
```

---

### Task 14: Shortcuts and resizable panels

**Files:**
- Create: `web/src/hooks/useHotkeys.ts`
- Create: `web/src/hooks/useResizablePanel.ts`
- Create: `web/src/components/workspace/ResizeHandle.tsx`
- Modify: `web/src/pages/WorkspacePage.tsx`

- [x] **Step 1: Add the hotkey hook**

One capture-phase `keydown` listener so it runs before CodeMirror's handlers. Ignore events while a dialog is open. Match `mod` as `metaKey || ctrlKey`.

| Shortcut | Action |
| --- | --- |
| `Mod+S` | Save the active tab (always `preventDefault`) |
| `Alt+W` | Close the active tab |
| `Mod+B` | Toggle the explorer |
| `Mod+J` | Toggle the console |

Do not bind or advertise `Mod+W`: browsers reserve it and do not deliver a cancelable event.

- [x] **Step 2: Make the panels resizable**

`useResizablePanel` + `ResizeHandle` for the explorer width (default 264, clamp 180–480) and the console height (default 240, clamp 120 to 60% of the viewport). Persist both per workspace in `localStorage`. Provide keyboard resizing on the handle for accessibility.

- [x] **Step 3: Add a discoverability hint**

Put a keyboard-shortcut hint in the toolbar so `Alt+W` is findable.

- [x] **Step 4: Verify and commit**

```bash
npm run lint && npm run build
```

Check: `Mod+S` saves without opening the browser's save dialog; `Alt+W` closes with confirmation when dirty; both panels resize, persist, and are reachable by keyboard.

```bash
git commit -am "feat(web): add workspace shortcuts and resizable panels"
```

---

### Task 15: Final verification

**Files:** none (verification only); update `README.md` if a user-visible workflow changed.

- [x] **Step 1: Lint and build**

```bash
cd web && npm run lint && npm run build
```

Both must pass with no errors.

- [x] **Step 2: Measure the regression that motivated the preflight review**

In a browser at desktop width:

- `.page-header__title` → `font-weight: 700`.
- `.field input` → `font-size: 14px`.
- `<html>` carries `color-scheme: light` or `dark` matching the active theme.

- [x] **Step 3: Walk every route in both themes**

At 1440, 1024, 768, and 480 widths: sign in, projects (create a project), project overview and modules, module detail (create a revision), workspace (open a file, edit, save, force a 409 in a second tab, create and delete files and folders, create a revision, queue a job, read the console, download the ZIP, resize panels, use the shortcuts), job page, handoffs, handoff detail (accept and watch the bell), theme persistence across reload, and sign out.

- [x] **Step 4: Confirm nothing was faked**

Cross-check the UI against design §11: no project rename or delete, no module rename or delete, no workspace delete, no directory rename, no per-project handoffs, no global job feed, no content search, no revision diff, no persisted read state. Any control implying one of these must be absent or disabled with an explanation.

- [x] **Step 5: Commit**

```bash
git commit -am "docs: note the reworked dashboard UX"
```

---

## Verification Commands

| Purpose | Command |
| --- | --- |
| Type check | `cd web && npm run lint` |
| Production build | `cd web && npm run build` |
| Dev server | `cd web && npm start` (port 3000, proxies `/api`) |
| Full stack | `docker compose up -d --build` |

## Commit Message Attribution

End every commit message with:

```
Co-Authored-By: Claude Code <noreply@anthropic.com>
```

End the pull request description with:

```
🤖 Generated with [Claude Code](https://claude.com/claude-code)
```
