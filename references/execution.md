# Execution and review across agents

Recheck capabilities and permissions for the current session, file and request. Keep the same artistic brief, rights, sound choices and quality standards on every host (GPT / Codex, Antigravity, Claude Code, etc.). Never infer capability from the host name, model version, installed plugins, an API key alone or a previous project. Vendor or model names belong only in provenance records, never in routing branches. Keep media local unless the user authorizes a transfer; paid API calls require user authorization.

## Pick the job and stage before working on audio

Use the table even without a shell. Prioritize the user’s actual request over capabilities declared inside a pasted brief. When Python is available, run `python scripts/route.py JOB [flags]` before production and check its JSON. Exit `1` means a missing capability or prerequisite. Exit `2` means invalid inputs. Run the checks yourself without asking the user to classify their agent.

| Job / Stage | Required flags | Route output & action |
| --- | --- | --- |
| `director` | Footage or description | Observe, recommend and get the brief. Never render on this route. |
| `original --stage stage1` | `--can-render` plus one of `--can-host-audio`, `--can-external-audio` or `--can-author-stems` | Fast Stage 1 draft (`music_route`: `host_audio` > `external_audio` > `fast_sketch`; `stem_route`: `dme` by default, `separated_local` only if explicitly separated, `native` for `fast_sketch`). Pure music only; keep original voice and frame-locked FX separate. |
| `original --stage stage2` | `--can-render --can-author-stems --remake-approved --reference-music PATH` | Commercial native-stem remake (`music_route: local_native_stems`, `stem_route: native`). Uses locked Stage 1 `out_vN/music.wav` outside `stems/` as Temp Track only. |
| `original` (legacy, no `--stage`) | `--can-author-stems --can-render` | Preserves v2.8.0 contract: requires native instrument stem authoring. |
| `edit` | `--source native --can-render` | Revise authorized existing native instrument tracks. Protect unchanged material. |
| `mix` | `--source flat`, `separated` or `native`, plus `--can-render` | Only for an explicitly requested mix or edit of existing assets. Label the actual source honestly. |
| `review` | Available material | Inspect only. Missing media or measurements stay unverified. |

### Capability & provenance guardrails

- **Stage 1 priority (by verified capability, never by product name):**
  1. `--can-host-audio` — authorized host music generation tool (e.g. Sound) → `music_route: "host_audio"`, `stem_route: "dme"`.
  2. `--can-external-audio` — user-authorized external music service (e.g. Lyria) → `music_route: "external_audio"`, `stem_route: "dme"`.
  3. `--can-author-stems` — host Agent writes lightweight code + real samples → `music_route: "fast_sketch"`, `stem_route: "native"`.
  If none of these is available, `route.py` returns `execution: "blocked"` with `missing: ["stage1_music_capability"]`.
- **Stage 2 strict gate:** Set `--can-author-stems` only after verifying that the permitted method can originate a fresh performance on independent native instrument tracks in this session. A stereo generator, equalizer bands or post-hoc separator **never** satisfies `--can-author-stems`. Stage 2 also requires explicit user remake approval (`--remake-approved`) and a locked Stage 1 music-only master (`--reference-music out_vN/music.wav`).
- **Render & QC gate:** Set `--can-render` after confirming local media access, permitted rendering and working verification tools (`doctor.py` checks local dependencies only; it establishes neither hearing nor creation rights).
- **On `blocked`:** Keep independent analysis and the confirmed brief. Name the exact missing capability before making any substitute. Stop the affected production step. Never auto-switch from Stage 2 to Stage 1, never silently split a stereo mix to pass Stage 2, and never show a successful delivery for a blocked job.
- **DME vs native stems (honest provenance):** DME means separate control over **D**ialogue/original voice, **M**usic and frame-locked **E**ffects — it is **not** independent instrument stems. Record per-track `source` (`ai_stereo`, `separated_local`, `native_stem`, `original_audio`, `generated_fx`), `source_id`, `role`, `generator` and `license` in `mix.json`. Never enable a bus track and sub-stems sharing the same `source_id` at the same time, and never mix a Stage 1 reference file into a Stage 2 remake. Never present a read-only Preview as an importable Studio project.

## Decide how to review each file

1. **Try real listening first.** Check whether this session can receive sound in its model input or through an authorized audio-capable reviewer. Use the actual requested media. If supported, pass a short excerpt from a known non-silent section. Confirm that time-specific musical details are perceptible, then cover the required intervals below. If a format fails, try an allowed local decoding of the same excerpt. A player button, playback for the user, transcript, waveform, process exit code or file path cannot prove hearing. Never upload a test clip to discover capabilities.
2. **Use measurements where hearing fails.** If no audio input exists, or the local retry still returns only text or metadata, use `--hearing unavailable` for that file. Record the reason once. A missing stream, a silent passage, unrun speech detection and inaccessible media are distinct. None implies an instruction to discard source sound.
3. **Handle partial access.** Preserve only the intervals actually heard. For any gaps in the required review, retry where possible, otherwise measure and list the gaps. Recheck changed files, even under the same name. Reference, user footage, isolated tracks, earlier edits and both encoded masters have independent evidence. Never carry hearing across revisions or agents. Treat inherited notes as context.

| Stage | With actual listening | Without actual listening |
| --- | --- | --- |
| Reference / Temp Track | Verify identity (SHA-256). For a registered clip hear all ten seconds; for Stage 2 listen to the locked Stage 1 `out_vN/music.wav` and note structure, tempo, instrumentation and rests in `plan.md`. | Use the verified eight-trait profile or `python scripts/cue.py profile FILE` for tempo hypotheses, two-second RMS, brightness and bass share. Disclose listening gaps and leave audible matching for user sign-off. |
| Direction | Compare sound to the image, dialogue, pauses and motion. | Inspect the picture, supplied timings and measured dynamics. Label interpretations as proposals. Preserve uncertain speech. |
| Production | Apply the full listening and creative challenge in [production](production.md) and SKILL.md. Compare revisions and Stage 1 vs Stage 2 at matched loudness (`cue.py ab`, target `<= 0.3 LU`). | Retain the same creative tests. Inspect planned returns, instrumentation changes, cue offsets, pauses and dialogue overlap. Verify encoded levels, true peaks, stereo, masking, transitions and timing from available reports. Treat findings as risk flags. Never certify memorability, feel, clarity or instrument isolation by statistics. |
| Delivery | Record source summary, file hashes, intervals, observations and fixes in `review.json`. | Report technical results (`audit.json`) independently from `review.json`. Supply precise review times and what to check. Deliver technically verified work when in scope, with listening pending. |

A technical `FAIL` still needs correction. If a required measurement fails, report it as unavailable. Never invent a pass. If the user explicitly requires completed listening, keep that requirement open until someone actually reviews it.

## Record evidence

Keep `audit.json` strictly for machine checks, and keep a project-local `review.json` beside it with the job, stage, provenance summary, blockers, per-file route, file SHA-256 hashes, actual heard `[start_s, end_s]` observations, limitations and pending review times. The `route.py` helper is offline and read-only: it validates reported coverage, cannot detect hearing on its own and never marks a job approved.

```sh
python scripts/route.py original --stage stage1 --can-host-audio --can-render
python scripts/route.py original --stage stage2 --can-author-stems --can-render --remake-approved --reference-music out_v1/music.wav
python scripts/route.py review --media out_v1/full.mp4 --media out_v1/music.mp4
python scripts/route.py review --media out_v1/full.mp4 --hearing unavailable
python scripts/route.py review --media out_v1/full.mp4 --evidence heard.json
```

Use `route.py review --media ...` to get each file's SHA-256. In a trusted project-local `heard.json`, key each array of `[start_s, end_s, observation]` rows by that full digest. Only enter real observations. A new digest has no evidence. For partial coverage, use the reported intervals and apply `review_unheard` to remaining required windows. Without a shell, keep the same record manually, mark unknown digests and never reuse unverified evidence.

## Matched host trials

Run three independent sessions with Codex, Antigravity and Claude Code. Obtain approval for each account, media transfer and cost limit before starting. The recorder runs locally and never calls a provider. Use a new directory on the same machine and a single unchanged brief and video. Include the creative direction, authorized inputs and acceptance criteria in the brief. Do not put secrets or billing account identifiers in these files.

1. Start just before giving the host its brief. Set the correct candidate version. Use --live only for a real authorized session. Omit it for a rehearsal.
2. Have that host follow the normal Stage 1 procedure, including a mix.json with provenance.stage set to stage1. Render into the new run's delivery subdirectory with cue.py finish and the critic enabled. Keep the machine audit unchanged.
3. Record each tool and version, source, fees and currency, failures and retries, listening gaps, fixes and limitations. Use null when cost is unknown. Include an explicit cost of zero only when confirmed. In listening, map each actual file SHA-256 to a list of [start_seconds, end_seconds, observation] rows. Omit files that were never heard. The recorder checks identity and intervals. Hearing remains self-reported.
4. Finish after the review. Elapsed time includes the whole session from begin to finish, including retries and human review time. For a blocked or failed attempt use status blocked or failed and supply a reason in failures. Keep the run and start a new directory for a retry. Recheck all changed files.

~~~sh
python scripts/host_review.py begin trial/codex input.mp4 brief.md --host codex --version 3.0.0-rc.2 --live
# Render and review the authorized result in trial/codex/delivery.
python scripts/host_review.py finish trial/codex input.mp4 brief.md evidence.json
# Use the same procedure for --host agy and --host claude in separate directories.
python scripts/host_review.py compare trial/codex trial/agy trial/claude
~~~

An example for a blocked run follows.

~~~json
{"status":"blocked","tools":[],"provenance":"No media sent","cost":null,"failures":["Account permission pending"],"listening":{},"pending":["Run authorized session"],"limitations":["No listening"],"fixes":[]}
~~~

For a delivered run set status to delivered and list the actual tools. The comparison checks the three hosts, matching stage, version, input, brief and core script and reference digests. It checks each delivery against its machine audit, probes the outputs again, rebuilds listening gaps from intervals and notes, and rejects replay listening claims or missing mandatory review items. Keep ffprobe available. The original video is not stored in the trial, so its stream metadata comes from the finish record. Host identity, fees and listening are self-reported. A local rehearsal cannot measure provider speed or cost. The command emits JSON. Exit 0 indicates three declared live deliveries were recorded, even if pending_review is true. Exit 1 indicates a rehearsal or incomplete set of deliveries. Exit 2 indicates invalid evidence. Check machine findings, remaining listening intervals and pending items separately before any release decision.
