# WebSentinel 2.0 — Automated Browser Test Report

- **Tool:** Playwright (`1.65.3`, Chromium) in `.venv` against live `http://127.0.0.1:8767`.
- **Console Errors:** `0` | **Uncaught Page Errors:** `0` | **HTTP 5xx Responses:** `0`

## Scenarios Verified
1. **Sidebar Scrolling (`1366x768`):** Before fix: `scrollHeight=827 > clientHeight=768`, `overflowY='visible'`. After fix: `overflowY='auto'`, `scrollHeight=679 > clientHeight=650`, `footerBottom=768`, scrolled to `Application Settings` and clicked cleanly.
2. **All 17 Navigation Views:** Clicked every sidebar item (`overview` through `settings`), confirmed `active` class and non-blank content.
3. **Website Management & URL Validation:** Tested invalid URL (`invalid_syntax`), nonexistent domain (`dns_unresolvable`), valid domain without scheme (`example.org` -> normalized & assessed), duplicate (`https://example.org/` -> `Website already exists: https://example.org (status: pending)`), pause/resume toast, and delete confirmation.
4. **AI Assistant View:** Confirmed `llama3:latest` displayed with separated Server / Model / Last Inference badges.
5. **Responsive Layout (6 Viewports):** `scrollWidth == innerWidth` (0 horizontal overflow) at `1920x1080`, `1366x768`, `1280x720`, `1024x768`, `768x1024`, and `390x844` (including mobile drawer open + `Escape` close).

## Evidence Screenshots (Scratch Directory)
- `before_sidebar_1366x768.png`
- `after_sidebar_settings_1366x768.png`
- `after_assistant_1366x768.png`
- `after_mobile_390x844.png`
