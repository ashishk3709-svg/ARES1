# ARES Telegram Group Bot — Consolidated Upgrade

This is a replacement build based on the available ARES FastTrack starter source and the saved upgrade specification. It is **not a byte-for-byte patch** of the phone's private `~/ARES` folder, which was not attached to this chat.

## Included
- Existing FastTrack commands retained where practical: `/start`, `/help`, `/ping`, `/id`, `/info`, `/stats`, `/admins`, moderation, rules, notes, AFK, weather/wiki, QR, sticker tools, `/qs`, and manual `/dl`.
- Fixed `/kick` to remove without leaving a permanent ban; expanded `/mute` restrictions; `/unmute` restores standard send permissions.
- `/lock` saves current group default permissions before restricting sending; `/unlock` restores the saved snapshot.
- `/tr` translates replied text or supplied text to English through MyMemory (internet required).
- `/rep` and `/leaderboard` backed by SQLite.
- Reply-to-message media filters for text, photos, stickers, GIFs, videos, documents, voice and audio. Exact keyword triggers a Telegram copy. Includes `/filters`, `/delfilter`, `/stop`, `/filterinfo`.
- Name changes are recorded when a member next speaks (no retroactive history).
- `/set_welcome_image`, `/set_goodbye_image`, `/set_action <name>`, `/set_group_photo`, `/media_settings`, `/reset_media`.
- Added friendly action commands: `/hug`, `/kiss`, `/slap`, `/poke`, `/pat`, `/wave`, `/cuddle`, `/highfive`, `/bonk`, `/dance`, `/cry`, `/laugh`, `/smile`.
- SQLite WAL for the new feature tables; private config is kept in `.env`.

## Install on Termux
1. Back up your existing project first: `cp -r ~/ARES ~/ARES_backup_$(date +%Y%m%d_%H%M)`
2. Extract this ZIP to a new folder, e.g. `~/ARES_UPGRADED`. Do not overwrite the old folder on the first run.
3. `cd ~/ARES_UPGRADED`
4. `pkg update && pkg install python ffmpeg -y`
5. `python -m pip install -r requirements.txt`
6. `cp .env.example .env` and edit `.env` locally. Never paste your token into chat or commit it.
7. `python -m py_compile main.py ares/*.py`
8. `python CHECK_PROJECT.py`
9. `python main.py`

## Telegram admin setup
Make ARES a group admin. For moderation, grant the corresponding delete/restrict/invite/pin rights. For `/set_group_photo`, grant Change Group Info. Telegram group permission behavior depends on the group's admin settings and the bot's granted rights.

## Important usage
- `/mute 10m` (reply to a member), `/unmute` (reply), `/kick` (reply), `/ban` (reply), `/lock`, `/unlock`.
- `/tr` (reply) or `/tr text to translate`.
- `/rep` displays your score; reply `/rep` to award one point; `/leaderboard` shows top 10.
- Reply to any message/media with `/filter keyword`; send that exact keyword later to replay it.
- `/set_welcome_image` and `/set_goodbye_image`: reply to a photo/GIF. `/set_action hug`: reply to a photo/GIF. `/media_settings` lists custom assets.
- `/set_group_photo`: reply to a photo; requires Change Group Info.

## Limitations / honest status
- No Telegram live-group tests were possible from this build environment. Verify moderation permissions in a private test group before using broadly.
- `/info @username` is not implemented as a global username resolver; reply-based `/info` and self `/info` work. Telegram bots cannot reliably look up arbitrary usernames in a group without an already-known user ID/context.
- The old `/translate` command remains a legacy stub; use `/tr`.
- The downloader uses yt-dlp for public URLs only. It does not bypass private accounts, logins, DRM, or access controls. Source sites may block downloads or change formats.
- Some legacy weather/wiki helpers in the starter use synchronous network calls; avoid treating this build as high-throughput production infrastructure.
- Custom media setup supports photo/GIF. Bot profile photo editing is not included; group photo is separate.
- `/flash` remains omitted because its requested behavior was never defined. Existing `/qs` quote-sticker behavior is retained.
- Name history begins after deployment; it cannot reconstruct earlier changes.

## Security
Keep `.env`, `ares.db`, logs and backups private. If a bot token was ever exposed, revoke it through @BotFather and use a fresh token. This ZIP intentionally excludes `.env` and databases.

## Link downloads and keyword media filters

- `/dl https://public-link` downloads supported, publicly accessible media and returns it to the chat. You can also reply to a message containing an HTTPS link with `/dl`.
- Pasting an HTTPS media link as a normal group message also triggers an automatic download attempt.
- Downloads are limited by `MAX_DOWNLOAD_MB` (default 45 MB). Private, login-gated, DRM-protected, or access-controlled sources are not bypassed.
- To save a sticker or other supported message as a keyword response, reply to that message with `/filter keyword` (admin only). When the keyword appears as a whole word or phrase in a later group message, ARES copies the original saved message back into the chat.
- `/filters` lists saved media keywords; `/delfilter keyword` removes one.
