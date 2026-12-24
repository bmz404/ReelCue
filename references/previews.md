# Optional, local style previews

The library and both local HTML pages open in English, independent of the browser and chat language. Keep the conversation in the user's language. Only pass `--lang` for an explicitly requested starting language. The selector follows the website order EN, 中文, 日本語, 한국어, ES, FR, DE, PT (`en zh ja ko es fr de pt`). Changing it preserves playback and the selected option. Labels and standard track names live in `preview-languages.json`. Public attribution text is kept verbatim.

Read `directions.json` for the editorial choices. Use `python scripts/preview.py list` from the skill root to check local availability. The catalog is independent of the recordings. No downloads, API keys, network service or music generation are required. If Python or FFmpeg is unavailable, recommend in text.

After selecting three directions in presentation order, substitute their exact IDs, an actual target and a fresh project output path. Choose the same representative 10 seconds for all three. Use the whole clip when shorter.

```sh
python scripts/preview.py compare target.mp4 retro-funk minimal-electronic playful-pizzicato --start 2 --seconds 10 --out project/compare.html
```

- Read JSON stdout. `text_only` means no page was created. Continue with the three written directions. If `partial`, label only the playable options. If `ready`, all three can be played. Never present a disabled choice as audible. Keep A/B/C in the exact command order.
- Open or attach the returned HTML locally where supported. The self-contained page uses a muted excerpt and local music clips, with no uploads. It never changes the target or the future mix. Switching compares the same moment. These are illustrative library excerpts, not newly scored picture or approvals. Show A/B/C below the player. Invite a letter in this chat or a copied style prompt in another ReelCue session. Keep the Studio link for the finished video. If local HTML is blocked, offer permitted files directly or stay in text. Do not publish a page containing user footage.
- If a preview fails, report the actual limitation briefly and keep the direction selectable. Never attach a silent or dummy substitute. A user's private reference is for their project only.

When local HTML playback is unavailable or unverified, prefer the MP4 fallback if rights permit. Add `--mp4` to the same command with a fresh output name. This also writes one MP4 per available option alongside the page. Check decoding before presenting those clips. Attach only when the preview rights cover standalone video comparison and include the returned credits. These are temporary style comparisons, separate from the original score delivered later.

## Music Library

Open [the local library](../library.html) to audition the nine included 10-second examples and copy their style prompts. Keep the style-previews directory next to library.html. The online edition lives at https://reelcue-studio.cashinmyhouse.workers.dev/library. Preview recordings are separate from the code license. Never reuse them as stems or loops.

## Add recordings

Use the default `style-previews` folder next to `SKILL.md` or pass `--library PATH` to list or compare. Each folder name is the stable ID in `references/directions.json`. No change to the director or engine is necessary.

```text
style-previews/
  retro-funk/
    preview.mp3
    license.md
```

Use a clean, audible excerpt (10 s for this collection). The first line of `license.md` must be exactly `preview_allowed: true` after verifying permission to distribute the excerpt in an offline comparison. Document source, attribution, terms and any restrictions on subsequent lines. The page displays that public credit text. Keep private contracts elsewhere. The approval flag is the maintainer's declaration, not legal verification. Do not mark assets with incompatible terms as approved. A missing, unapproved, too short, silent or undecodable clip is unavailable. Never use a preview to make the final score.

For a new direction add one catalog entry with a unique lowercase hyphenated ID, English and Chinese names and a brief scoring idea. Re-run `list`. The built-in set is a starting point. The user can always choose their own reference.

## Recording notes and handoff

When connecting your music, store its own public arrangement notes beside preview.mp3 in prompt.json, for example:

```json
{"zh":"干净的十六分音符吉他与切分贝斯交替，品牌露出前留半拍。","en":"Alternate clean sixteenth-note guitar with syncopated bass. Rest for half a beat before the brand reveal."}
```

Use the exact recording’s notes when present. For `prompt.json`, supply `en` plus available translations keyed by language code. Missing translations use the same recording’s English notes. Without this file the page uses the catalog’s `direction` and `direction_<code>` fields. Use the language codes themselves for localized style names. Keep private production instructions out of public entries. The copy button follows the active option and language. The code contains the stable direction ID and first 12 hex digits of the original preview MP3 SHA-256. For an exact match to a registered original MP3, the copied prompt also contains eight localized style traits, the stable public URL, full SHA-256 and instructions to listen and write fresh music. [Reference handling](style-guide.md) covers local lookup and verified fallback. No private paths or temporary URLs enter the clipboard. A different recording with the same style name gets no borrowed profile. The text is a style selection for the director, separate from the final production prompt.

## Finished video

After final checks, create a local ReelCue Preview page for the delivered cut. Use a new filename and the same output directory as the verified master. Skip this for a restricted deliverables list, audio-only delivery or a request to skip HTML.

```sh
python scripts/preview.py show project/full.mp4 --stems project/stems --out project/preview.html
```

The page plays the complete MP4 with its original mix. It has one player, no style choices and a link to ReelCue Studio. Both Studio links go directly to the paid ReelCue Studio card in the official store at `/?lang=<selected language code>&from=preview#studio-pricing` without checking purchase or activation status. Send no files, choices, paths or credentials. Do not imply automatic import. Do not upload the page or media. The comparison page has no Studio link.

Check JSON stdout. Up to 80 MiB the HTML contains the exact MP4. Larger files or `--linked` use the adjacent file named in `companion`. Keep both files together and mention this when sharing them. Verify the duration, sound, seeking and link locally before delivery. If the browser blocks local playback, supply the master directly.

Pass the exact folder used for this render with `--stems`. Include `--music-only` for music.mp4. The panel shows active source tracks, groups timed events by bus and plots their normalized peak envelopes. Faders show project trim in dB, not perceived loudness. Set localized instrument labels (language codes as keys, English fallback) in mix.json under `preview_names` keyed by track ID, e.g. `{"lead":{"zh":"长笛","en":"Flute"}}`. Check the row count, names and timing against the mix before delivery. For an imported flat master with no project, omit `--stems` and disclose that there are no separate tracks. Do not fabricate waveforms, transfer private audio or promise the HTML is an editable Studio project.
