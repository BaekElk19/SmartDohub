# WeChat inline collector L5 acceptance

Date: 2026-07-28

Candidate: `2.0.0-rc.3`

Scope: user-controlled local account; all recorded evidence is reduced to status,
counts, content lengths and capability fields. No account name, fakeid, article URL,
Token, Cookie, QR payload or proxy value is retained here.

## Result

The real-platform checks that can run without interactive account actions passed
after one L5-found defect was fixed. Formal `2.0.0` remains blocked on a fresh QR
scan/bizlogin and destructive or platform-triggered recovery scenarios. The
deliverable therefore remains a release candidate.

| Scenario | Result | Redacted evidence |
|---|---|---|
| Existing authenticated session | PASS | status `authenticated`; not expired; persisted source is `inline-login` |
| Fresh login session and QR image | PASS | HTTP 200/200, image response, 5,811 bytes |
| Fresh QR scan and `bizlogin` completion | SPLIT EVIDENCE / USER REPEAT PENDING | the current valid credential proves a prior real inline `bizlogin`; fresh session/QR passes; unscanned `bizlogin` returns 400 and leaves the credential byte-identical; repeating administrator approval requires a new scan |
| Account search | PASS | 5 results; exact fakeid match for the owned account |
| More-than-20 pagination | PASS | 4 pages, 64 articles, 64 unique identities, all URLs present |
| July public and owned article parity | PASS | both `public` and `owned_authenticated` are available with 3,126 text chars, 8,370 HTML chars, 2 images, 4 audios and 6 ordered media entries |
| May owned old article | PASS | `owned_authenticated`, available, 13,865 text chars, 1 audio |
| Same May article via public mode | PASS | HTTP 422, `WECHAT_PRIVACY_RESTRICTED` |
| Owned metrics refresh | PASS | 62 available and 62 matched articles from `mp_backend` |
| Invalid fakeid | PASS AFTER FIX | initial real response incorrectly reused the owned list; fixed to HTTP 422 `WECHAT_INVALID_ACCOUNT` before article request and without creating account storage |
| Verification/CAPTCHA recovery | OFFLINE PASS / REAL PENDING | deterministic fixture pauses the credential; deliberately triggering a real challenge is not safe |
| Expired credential recovery | PASS, CONTROLLED REAL CREDENTIAL | temporary past expiry produced status `expired` and HTTP 401 `WECHAT_AUTH_REQUIRED`; original credential was restored byte-for-byte, temporary backup removed, process restarted and exact real search passed |
| 429/5xx/timeout recovery | OFFLINE PASS / REAL PENDING | bounded retry count, backoff and stable errors are deterministic; platform faults were not deliberately induced |
| Multiple `appmsgex` and exact `aid/msgid` | PASS, DETERMINISTIC | all entries are retained and the requested second aid resolves to its own URL |
| Metrics/content concurrent writes | PASS, DETERMINISTIC | 100 same-account writes retain both metrics and ordered rich-media/content fields |
| Pure image/type 7/8/10/`mpvoice` | OFFLINE PASS | core, contract, JSON, Markdown and UI fields retain ordered media |

## L5 defect and closure

The real invalid-fakeid probe exposed that `appmsgpublish` can ignore an unknown
fakeid and return the currently authenticated account's list with `ret=0`. The
previous code accepted that response as the requested account.

The product boundary now permits article-list requests only when either:

1. the requested fakeid exactly matches the authenticated credential; or
2. the external account was matched by `searchbiz` and the validated identity was
   persisted in account metadata for subsequent history pages.

The regression test asserts rejection happens before the article-list request.
The real probe then returned HTTP 422 with `WECHAT_INVALID_ACCOUNT` and created no
synthetic account directory.

## Promotion rule

Do not create or announce `v2.0.0` until the remaining real rows are completed by
the account owner and all L0-L4 gates are rerun after any resulting fix. A new RC
may be tagged because the implemented fixes and credential-free gates are closed.
