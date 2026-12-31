# Browser application

The [root layout](https://github.com/9046balaji/Time-Table/blob/main/frontend/src/app/layout.tsx) sets the theme and wraps page content in MotionConfig, AuthGate and AppShell. The shell provides shared navigation. App Router folders under `frontend/src/app` define workflows. Keep browser events, storage and interactive state in client components.

## Follow a data request

1. A page selects a version, institution context and filters. Keep temporary form edits separate from the last accepted server response.
2. The [Axios client](https://github.com/9046balaji/Time-Table/blob/main/frontend/src/lib/api.ts) attaches session metadata. Response interceptors compare the request generation with the current session. A delayed response from an earlier login must never repopulate the new session.
3. The client maintains an in-memory cache and generation counters. Invalidate affected reads after changes. Scope any new cache key to all relevant filters and clear tenant state on a session change. Zustand supports shared client state. PostgreSQL remains authoritative.

## Add a page

Create a route folder with `page.tsx`. Reuse the shell, typed API methods and permission checks from the closest workflow. Mirror the same access restriction on the server. Hiding a menu item only changes navigation.

Show progress while data loads. Distinguish a successful empty result from a forbidden request or failed fetch. Use the route loading and error boundaries for navigation and rendering failures. Handle rejected mutations at the form so the user can retain unsaved edits.

Use theme variables from `globals.css` and respect the root reduced-motion setting. Preserve keyboard focus after dialogs close. Label controls, include text for status colors and keep row and period headers available when a wide timetable scrolls.

## Test the transition

Run [frontend checks](developer-guide.md). Delay one request, switch accounts and release the old response. Confirm that earlier records never appear. Repeat with a forbidden response, an empty term, narrow viewport, keyboard navigation and reduced motion.
