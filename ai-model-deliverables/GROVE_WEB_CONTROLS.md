# Grove web access and owner controls

## What was built

`experiments-ai-model-patch/bench/grove_web.py` (tests: `test_grove_web.py`, 13 passing).

- **Option 1, one page on request.** `fetch URL` runs only when you run it. Grove does not start a fetch itself.
- **Option 2, scheduled pages.** `schedule URL --hours N` lists a page. `sync` fetches the listed pages that are due. The minimum interval is 24 hours.
- **Option 3, open browsing.** Built behind the gate described below. Off by default.

## Owner controls (all enforced in code)

| Rule | How it is enforced |
| --- | --- |
| Off by default | `web/web.json` starts with `enabled: false`. Every fetch and every sync re-reads it. |
| Stop everything at once | `disable` sets it to false. A sync in progress stops before its next URL. |
| Only hosts you approve | `allow HOST`. Requests to other hosts are refused, and so are redirects to them. |
| Robots.txt | Honored for the `GroveFetch` user agent. A missing file means no rules. Any other error means no fetch. |
| Limits | Pages up to 2 MiB, HTML or plain text only, 20-second timeout. |
| Nothing runs or changes | Fetched text is stored as data in `user/`. It is never executed, and no model is trained, changed, or resumed. |
| Writes confined | The module writes only under `<library>/web/` and the library's `user/` folder. A test checks that repository files are untouched. |
| Audit trail | Every control change, fetch, refusal and error is appended to `web/web_log.jsonl`. |

Commands:

```sh
python bench/grove_web.py allow docs.example.org
python bench/grove_web.py enable
python bench/grove_web.py fetch https://docs.example.org/page.html --subject homesteading
python bench/grove_web.py schedule https://docs.example.org/page.html --hours 48
python bench/grove_web.py sync
python bench/grove_web.py log
python bench/grove_web.py disable
```

## Option 3: open browsing and its gate

Open browsing (`browse URL`) is separate from the allowlist. It needs three things before any request is sent:

1. `enabled` is true and `open_browsing` is true (`open-on`).
2. The domain has been approved by you (`approve-domain`). Approval is per domain, and every redirect target must be approved too.
3. The domain is not on the malware or adult list, and is either not on the ads list or you have allowed it with `allow-ads`.

The gate runs in this order, and any failure refuses without a request:

| Step | Rule |
| --- | --- |
| Address | http or https only; no user name or password in the address |
| Malware | the host, or any parent domain, is on the malware list: the StevenBlack unified list minus the ads list (about 85,000 domains). Never overridable. |
| Adult content | the host, or any parent domain, is on the StevenBlack porn-only list (about 77,000 domains). Never overridable. |
| Ads | the host, or any parent domain, is on the AdAway ads list (about 6,500 domains). Opens only if you have run `allow-ads` for it. |
| Approval | open mode: approved by you; allowlist mode: on the allowlist |
| Robots | robots.txt for GroveFetch; a missing file means no rules, any other error means no fetch |
| Content type | HTML or plain text only; at most 2 MiB |
| Active content | pages with iframe, object, embed or applet are refused |
| Adult terms | pages with adult-content terms in the title or body are refused |

Blocklists apply to approved and allowlisted hosts alike. Approving a domain does not override any list. Only the ads list can be overridden, and only by you, with `allow-ads HOST`. The lists come from fixed GitHub sources (StevenBlack/hosts and AdAway) and are installed only when you run `update-blocklists`. Until they are installed, nothing is fetched.

`allow-ads` covers the host and its subdomains. `revoke-ads HOST` removes it. Each change is logged.

The ads list and the malware list are not fully separate. The unified list mixes ads and malware, so the malware tier is the unified list minus the AdAway list. A domain that AdAway lists as an ad provider could also host malware. That is the residual risk of the override, and it is why the override is limited to the ads tier.

Commands:

```sh
python bench/grove_web.py update-blocklists
python bench/grove_web.py open-on
python bench/grove_web.py approve-domain docs.example.org
python bench/grove_web.py browse https://docs.example.org/page.html --subject homesteading
python bench/grove_web.py allow-ads ads.example.net   # only for a listed ad domain you have checked
python bench/grove_web.py revoke-ads ads.example.net
python bench/grove_web.py open-off      # stops open browsing; scheduled allowlist pages continue while enabled
```

Checks run here: 26 tests pass (the gate, ads override, redirects, robots, size and type limits, scheduling, and writes confined to the library). The live lists were installed from the sources: unified 91,974 entries, adult 76,843, ads 6,538. `www.pornhub.com` is refused as adult, and an override does not change that. `doubleclick.net` is on the ads list: refused until `allow-ads`, then it passes the gate.

Limits you should know about:

- **Lists are not complete.** A malicious or explicit site that is on neither list, and that avoids the listed terms, can still get past the gate. The gate reduces the risk; it does not remove it.
- **The content screen is a heuristic.** The adult-term list is short, and the active-content check looks only for the four tags above.
- **Storage is text only.** Grove stores the extracted text. It does not run scripts, open downloads, or follow links on its own.

## Settings page

Open **Settings** in the sidebar. Everything is grouped in four tabs:

- **General**: read answers aloud (when a speaker is set up). Model and style stay in the chat header. A **Voice** card sets the device voice, speed and volume, with a checked list of voices from the device. A **Chat styles** card lists the styles the header menu offers.
- **Web access**: a status line with a **Stop all web access** button, which is always at the top. Below it, one card per control:
  - the web access switch;
  - 1 · Pages I ask for (the site list);
  - 2 · Scheduled pages (add, remove; at most every 24 hours; each site must be on list 1);
  - 3 · Open browsing (switch and approved domains);
  - Ads exceptions (allow or remove an ads-list site);
  - Blocklists (what is installed and when, and an update button).
- **Training & library**: the latest training status, with a button that opens Learn & train. **Training defaults** sets the values new runs start with (steps 1–2000, width 2–512, heads 1–32, layers 1–12, context 1–1024, rope, learning rate). The public library's sources are listed by subject, with licence and size.
- **Activity**: every page opened or refused, and every setting change, newest first.

Saving checks each value before anything is written. Invalid values are refused with the reason, and nothing is changed. Valid values are written to `settings.json` (only the keys they own) and applied to the running app. After a voice save, the `grove-voice` service restarts so the new voice applies at once. It restarts only if it is already running; a stopped or disabled service is never started by a save. The page shows the result, for example that the service restarted, is not running, or failed to restart. The eight chat styles are Default, Evidence reader, Reference QA, Brief, and the new Friendly, Step by step, Plain English and Formal. New styles appear in the header after the dashboard restarts. A training run already in progress is not changed. `voice-00`, the read-aloud voice, is not connected to the device yet; the device uses espeak-ng.

Every save is written to `settings_changes.log` with the time and the values changed.

Every change runs the same `grove_web.py` command as the command line, so the gate is the same. The page cannot skip a check. A refusal is shown with its reason.

Server side: `web_settings.py` (tests in `test_web_settings.py`) and `settings_panels.py` (tests in `test_settings_panels.py`). `GET /panels` returns the cards. `POST /api` with `{"action": "panels", "command": "save-voice" | "save-training"}` saves them. `GET /status` now includes the training defaults for the Learn form. The dashboard reads `GET /web` and accepts `{"action": "web", "command": ...}` on `/api`, with the same `X-Pi` header check as the other actions. Two settings in `settings.json` are optional: `bench` (the folder with `grove_web.py`, default `experiments/ai-model-patch/bench`) and `web_library` (the library folder, default `grove-data`).

Checks run here: 62 tests pass (including 8 library tests) (26 gate tests, 10 web settings tests and 18 settings tests, including validation of voice, speed, volume and training values, and a check that a refused save writes nothing). The page was not opened in a browser: no browser is installed in this sandbox. The HTTP routes were tested against a small test server that uses the same `web_settings.py`: the page loads, the header check refuses requests without it, adult and malware sites are refused on schedule, and stop turns everything off. The full dashboard could not be started here because it needs the Pi hardware modules.

## Library

Open **Library** in the sidebar.

- **Source texts**: all 30 public sources, grouped by subject, with licence and size. Search by title or subject. **Read** opens the full text in the reader, 20,000 characters a page, with Previous and Next. **Load into this chat** puts the source into the chat you are in, through the same loader as uploads, so Grove can answer from it and cite it. Loading a source already in that chat does nothing.
- **Books saved in this chat**: books uploaded in Learn & train and sources loaded here. **Read** shows the passages in order. Each chat keeps its own books, so a book is only visible in the chat it was saved to.
- The reader is read-only. Opening a text changes nothing.

The public sources are read from the clean `train` text of each source in the public corpus. A source is read only by its ID from the manifest, so a page cannot name any other file. Some texts still begin and end with Project Gutenberg licence boilerplate. The corpus footer fix is still open, so that boilerplate appears in the reader as well.

Server side: `library_reader.py` (tests in `test_library_reader.py`). `POST /api` with `{"action": "library", "command": ...}` accepts `list`, `read-source`, `read-book`, and `load-source`.

Checks run here: 8 library tests pass. Over HTTP against a test database, a source was read, loaded into one chat, read back in order, refused in another chat, and refused a second load as already loaded. The reader was not opened in a browser, because none is installed here.

## What is not yet enforced

These statements come from the rules you set. They are not yet true for the whole device.

- **No self-modification of code or device.** The web module cannot modify code or settings, and the tests show this for itself. Nothing audits the rest of the application yet. For example, the dashboard has a configuration restore that replaces `settings.json`. It is a user action, but the write paths have not been reviewed one by one. That review should happen before this rule is claimed for the whole device.
- **Behavior changes need consent.** Adding fetched pages changes what search returns, but it does not change the model or the code. A training run still needs you to start it.
- **Obeying your commands regardless of what Grove has learned.** The model produces text. Actions such as fetching, writing files, and training are triggered by code paths and by your commands, not by model output. That is the design, but it has not been audited end to end.

## Next steps

1. Audit every write path in the application, and list each one that the owner does not start directly.
2. Add a review gate for any change to code, settings, or hardware, and keep a permanent record of owner approvals.
3. Define the safety gate for open browsing before any option 3 work begins.
