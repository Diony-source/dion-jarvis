---
name: playwright-mcp
description: >-
  Automate, inspect, and verify web UIs using Playwright MCP (@playwright/mcp) tools.
  Use when testing the dion-jarvis Web HUD, browser extension pages, OAuth callbacks,
  DOM state transitions, console errors, network requests, or taking visual screenshots.
---

# Playwright MCP Browser Automation (`@playwright/mcp`)

Use Playwright MCP tools via structured accessibility snapshots rather than brittle CSS guessing.

## Core Interaction Loop

1. **Navigate:** Call `browser_navigate` with the target URL (e.g., `http://127.0.0.1:8765`).
2. **Inspect Accessibility Tree:** Call `browser_snapshot` before clicking or typing so every element has an exact `ref` and accessible label.
3. **Act Using Snapshot Refs:**
   - Click controls with `browser_click` (`element`, `ref`).
   - Fill single inputs with `browser_type` or multi-field forms with `browser_fill_form`.
   - Choose dropdown values with `browser_select_option`, send shortcuts with `browser_press_key`, and manage multiple windows with `browser_tabs`.
   - Wait for async UI/API updates with `browser_wait_for`.
4. **Verify State & Diagnostics:**
   - Inspect runtime errors with `browser_console_messages` (confirm `0` uncaught errors).
   - Verify HTTP endpoints and payloads with `browser_network_requests`.
   - Capture visual confirmation with `browser_take_screenshot` or test layout viewports with `browser_resize`.
   - Run read-only DOM assertions with `browser_evaluate`.
5. **Clean Up:** Close temporary pages with `browser_close` when finished.

## `dion-jarvis` Local HUD Verification Checklist

- Confirm `http://127.0.0.1:8765/` renders without console or failed `/api/state` errors.
- Verify `/api/state` reflects live config flags (`has_groq_key`, `has_spotify`, `voice_running`, `browser_bridge_connected`) without leaking raw secrets into rendered DOM text.
- If testing responsiveness across desktop and phone HUD layouts, re-test at both `1280x800` and `390x844` via `browser_resize`.
