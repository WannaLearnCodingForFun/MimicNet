# Platform integrations

Every connector offers the same functions: connect, receive, send, status, and close. The agents never call a platform directly.

| Platform | API used | You need | Main limits | Tested |
|---|---|---|---|---|
| Telegram | Bot API, long polling | Bot token | The other person must write first. No older history. | Stand-in server |
| Messenger | Graph API, signed webhook | Page token, app secret, verify token, https address | Testers need a role on the app before App Review. Replies within 24 hours. | Stand-in server |
| Instagram | Instagram API, signed webhook | User token, app secret, verify token, https address, professional account | As above | Not yet |
| WhatsApp | Cloud API, signed webhook | Access token, phone number ID, app secret, verify token, https address | Meta restricts general-purpose AI assistants. Confirm that your use is allowed. | Not yet |
| X | API v2 direct messages, polling | User access token | Depends on your developer plan. No encrypted chats. | Not yet |
| Stores | Playwright, isolated browser | Address listed in `AUTHORIZED_SITES` | Stops at logins, CAPTCHAs and other addresses | Real browser, both test stores |

Instagram, WhatsApp and Messenger share one app secret and verify token.

**Status words.** Connected: credentials checked with the platform. Restricted: only part of it works, with the reason shown. Pending Approval: credentials missing. Error: the platform refused or could not be reached. Verified live is separate and needs real traffic both ways.

**External services.** Only the platforms you connect. The model runs locally through Ollama, and a model on another computer is refused unless `ALLOW_EXTERNAL_AI=1`.

**Webhook.** `GET` and `POST` at `/webhooks/meta`. Requests without a valid `X-Hub-Signature-256` are rejected.
