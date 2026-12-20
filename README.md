# DraftKings login and My Bets inspection

This script opens `https://myaccount.draftkings.com/auth/login` in Chrome,
fills in your username and password, and submits the login form. Chrome stays
open so you can inspect the result and complete any interactive verification.
Press Enter in the terminal when you are ready to close Chrome.

By default, the script stops after login submission. The optional capture mode
opens My Bets using the same browser session and records the requests the page
makes. Submission alone does not confirm that login succeeded.

Requires Python 3.9+ and Google Chrome. Selenium Manager locates/downloads the
matching driver; set `DK_CHROMEDRIVER` if you already have one installed.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
chmod 600 .env
```

Set `DK_USERNAME` and `DK_PASSWORD` in `.env`, then run from an interactive terminal:

```sh
.venv/bin/python draftkings_session.py
```

To inspect how the My Bets cards load:

```sh
.venv/bin/python draftkings_session.py --capture-mybets --capture-seconds 60
```

Complete login and any verification in Chrome, then press Enter in the terminal.
The script opens `https://sportsbook.draftkings.com/mybets` and captures Fetch/XHR
responses for 60 seconds after navigation. During that time, open the relevant
tabs, expand cards, or scroll to trigger lazy loading. Increase the duration if
needed. Chrome remains open afterward until you press Enter again. Capture mode
requires an interactive terminal; keep `DK_HEADLESS=false` for manual inspection.

Each run creates a private directory under `captures/` (git-ignored):

- `index.json` maps each request's endpoint, query parameter names, HTTP method,
  status, and MIME type to a saved response file. It also records failed requests,
  non-JSON responses, unavailable bodies, and unfinished requests.
- `response-0001.json`, etc. contain the actual JSON responses. Look for your bet
  IDs, selections, statuses, scores, or outcomes and compare them with the cards.
- `field_hints` in the index lists matching field names to help find candidates.
  These hints do not establish that a response represents your current bets.

The page URL is a UI route; the underlying API URLs must be observed. A modern
page commonly loads a shell and then requests JSON to populate its cards. Live
status can also arrive through polling, WebSockets, or server-sent events.
The index lists observed WebSocket endpoints, but this tool does not capture
streaming messages or data embedded in the HTML and may miss service-worker traffic.
Use Chrome DevTools → Network → Fetch/XHR to inspect requests directly; use the
WS filter and Messages panel if status updates arrive through WebSockets.

Capture mode saves completed JSON Fetch/XHR responses from all origins used by
the page, so some files may contain unrelated configuration or analytics data.
It observes browser traffic without replaying requests or placing bets. Headers,
request bodies, and URL query values are omitted; login events are discarded
before navigation. Response JSON is saved as received and may contain private
account data or tokens, so review it before sharing. Files have owner-only
permissions. Use `--capture-dir PATH` to choose a different parent directory.

An empty capture does not prove there is no API. Check login state, location or
consent prompts, the capture duration, and the Network panel. Responses may be
unavailable if Chrome evicted their bodies. This script does not automatically
verify authentication or establish which endpoint is authoritative for live status.

Exported environment variables take precedence over `.env`. The login URL is
hardcoded; no target URL or signed-in page selector is required.

Chrome is visible by default. Use Chrome's Inspect tool to adjust the optional
CSS selectors in `.env` if needed. The supplied selectors have not been verified
against the current login page. If a consent prompt covers the form, dismiss it
within `DK_TIMEOUT` seconds (30 by default). Set `DK_USERNAME_SUBMIT_SELECTOR`
for a form that submits the username before showing the password field.
The script supports elements in the main document; iframe or shadow-DOM forms
require adapting the element lookup.

Credentials are only entered on DraftKings HTTPS hosts. Chrome uses a temporary
browser profile. No live login has been verified as part of this setup.

Run the offline tests after installing dependencies:

```sh
.venv/bin/python -m unittest discover -s tests -v
```
