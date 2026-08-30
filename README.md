# typhoon_notification_tw

Checks Taiwan's NCDR 停班停課 (work/school suspension) alert feed once a day
and notifies you via Slack and/or email when a suspension is currently in
effect. Runs on a GitHub Actions schedule — no server needed.

## How it works

- `notifier.py` fetches
  `https://alerts.ncdr.nat.gov.tw/JSONAtomFeed.ashx?AlertType=33`.
- The feed keeps a rolling window of recent entries, so the script only
  treats an entry as "currently a suspension" if its `expires` timestamp is
  still in the future (Asia/Taipei time) — this avoids re-notifying on old,
  already-expired entries.
- If nothing is currently active, the script exits quietly (no notification,
  no error).
- `.github/workflows/cron.yml` runs it daily at **22:00 Asia/Taipei**
  (`0 14 * * *` UTC — Taiwan is UTC+8, GitHub Actions cron is UTC-only).

## Local development

```bash
pip install -r requirements.txt
cp .env.example .env   # fill in real values
python notifier.py
```

`.env` is loaded automatically via `python-dotenv` and is git-ignored —
never commit it.

## Notification channels

Both channels are independently toggleable via env vars; either, both, or
neither can be active.

### Slack

Set `SLACK_AUTH_METHOD` to `token` or `cookie`.

- **`token`** — a normal Slack bot token (`chat:write` scope), posts via
  the standard `chat.postMessage` API.
- **`cookie`** — authenticates as a logged-in browser session instead of a
  bot token. `SLACK_COOKIE` packs two values as `"<xoxc client
  token>:<d cookie value>"` (both extracted from browser devtools while
  logged into Slack: the `xoxc-...` token from `localStorage`, and the `d`
  cookie for the `*.slack.com` domain).

Both methods need `SLACK_CHANNEL` (a channel ID, e.g. `C0123456789`) set.

### Email

Set `ENABLE_EMAIL=true` and fill in the SMTP settings. Sent over
SMTP+STARTTLS via `smtplib`.

## GitHub Actions setup

Add these under the repo's **Settings → Secrets and variables → Actions →
Repository secrets** so the scheduled workflow can read them:

| Secret name | Required when | Notes |
|---|---|---|
| `SLACK_AUTH_METHOD` | using Slack | `token` or `cookie` |
| `SLACK_TOKEN` | `SLACK_AUTH_METHOD=token` | Slack bot token |
| `SLACK_COOKIE` | `SLACK_AUTH_METHOD=cookie` | `"<xoxc-token>:<d-cookie-value>"` |
| `SLACK_CHANNEL` | using Slack (either method) | channel ID |
| `ENABLE_EMAIL` | to use email | `true` or `false` |
| `EMAIL_SMTP_HOST` | `ENABLE_EMAIL=true` | e.g. `smtp.gmail.com` |
| `EMAIL_SMTP_PORT` | `ENABLE_EMAIL=true` | e.g. `587` |
| `EMAIL_USER` | `ENABLE_EMAIL=true` | SMTP login / From address |
| `EMAIL_PASSWORD` | `ENABLE_EMAIL=true` | SMTP password / app password |
| `EMAIL_TO` | `ENABLE_EMAIL=true` | recipient address |

You don't need to set secrets for channels you're not using — the script
skips a channel gracefully if its config is missing or its enable flag is
off.

The workflow also has a manual `workflow_dispatch` trigger, so you can run
it on demand from the Actions tab to test your secrets without waiting for
the daily schedule.
