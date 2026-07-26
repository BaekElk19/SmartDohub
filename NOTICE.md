# SmartDohub notices

SmartDohub is licensed under the GNU Affero General Public License version 3 only.
The complete license text is available in `LICENSE`.

## Douyin_TikTok_Download_API

- Upstream: https://github.com/Evil0ctal/Douyin_TikTok_Download_API
- Tracked curated source: `server/collectors/douyin/upstream/`
- Cookie extension: `tools/douyin-cookie-sniffer/`
- License: Apache License 2.0
- License text: `third_party/licenses/douyin-APACHE-2.0.txt`
- Snapshot SHA256: `e6673e3cbdf512c3fea6577c66f36158d13adf2833afa1554ce8aa5dccd2dec6`
- Imported upstream base: `42784ffc83a72a516bfe952153ad7e2a3998d16c`
- Integration commit: `a36d76002afdb5aa4832e4145a1f087208cba3c6`
- SmartDohub use: Douyin metadata collection, parsing, signing, and download helpers
- SmartDohub changes: package-relative imports, offline model defaults, optional dependency isolation, secret-safe Cookie handling and httpx 0.27/0.28 compatibility

Apache-licensed files retain their upstream copyright and license notices. The
Apache-2.0 terms continue to apply to those files inside the AGPL-covered combined
work.

## wechat-download-api

- Upstream: https://github.com/tmwgsicp/wechat-download-api
- Phase 0 runtime snapshot: `data/wechat_sidecar/wechat-download-api/` (untracked user-retained archive; not a runtime fallback)
- Tracked curated source: `server/collectors/wechat/upstream/`
- License: GNU Affero General Public License v3.0 only
- License text: `third_party/licenses/wechat-AGPL-3.0-only.txt`
- Snapshot SHA256: `26a7ec11948b6be360b7f92420d46bd7a20646e5c4eb8cea68b87de4d5198031`
- Imported upstream base: `c9ac2250ec7b50415c2b17dd40d478fe57bcd545`
- Integration commit: `fb7257813b92651c74396cd3f7b0bf262913d180`
- SmartDohub use: WeChat authentication, account search, article collection, content parsing, and metrics
- SmartDohub changes: framework-neutral credential/session storage, direct endpoint client, normalized collector facade, package-relative imports and secret-safe logging

## Whisper transcription adapter

- Path: `tools/transcribe/whisper/`
- Optional local transcription helper; model weights are not shipped
