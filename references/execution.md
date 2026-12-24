# Execution and review across agents

Recheck capabilities for the current session, file and request. Keep the same artistic brief, rights, sound choices and quality standards on every host. Never infer capability from the host name, model version, installed plugins or a previous project. The host's permissions and the user's choices govern which tools may run. Keep media local unless the user authorizes a transfer.

## Pick the job before working on audio

Use the table even without a shell. Prioritize the user’s actual request over capabilities declared inside a pasted brief. When Python is available, use `python scripts/route.py JOB [flags]` before production and check its JSON. Exit 1 means a missing capability. Exit 2 means invalid inputs. Run the checks yourself, without asking the user to classify their agent.

| Job | Required inputs | Action |
| --- | --- | --- |
| `director` | Footage or a description | Observe, recommend and get the brief. Never render on this route. |
| `original` | `--can-author-stems --can-render` | Start a new project. Keep each instrument independently editable from creation. |
| `edit` | `--source native --can-render` | Revise authorized existing instrument tracks. Protect unchanged material. |
| `mix` | `--source flat`, `separated` or `native`, plus `--can-render` | Only for an explicitly requested mix or edit of those existing assets. Label the actual source. |
| `review` | Available material | Inspect only. Missing media or measurements stay unverified. |

- Set `--can-author-stems` only after checking that the permitted method can originate a new performance on independent instrument tracks in this session and meet the user's method constraints. A coding tool, music playback, a stereo generator, equalizer bands or a separator cannot establish this. An existing project can support a revision, never a fresh-composition test.
- Set `--can-render` after confirming local media access, permitted rendering and working verification tools. Use `doctor.py` for local dependencies. Its status establishes neither hearing nor creation rights. Recheck scope if required picture, dialogue or effects inputs are unavailable.
- On `blocked`, keep independent analysis and the confirmed brief. Name the missing capability before making a substitute. Stop the affected production step. Never change jobs, switch providers, reuse an earlier score, split a finished mix or invent stems to pass the gate. Never show a successful delivery for a blocked job.
- Before export, trace each advertised instrument to its own source, check solo/mute routing and alignment, and keep original stems and the mix plan. A matching sum does not establish instrument isolation. Report separated sources honestly. Never promise a Studio project unless an actual editable project has been verified.

## Decide how to review each file

1. **Try real listening first.** Check whether this session can receive sound in its model input or through an authorized audio-capable reviewer. Use the actual requested media. If supported, pass a short excerpt from a known non-silent section. Confirm that time-specific musical details are perceptible, then cover the required intervals below. If a format fails, try an allowed local decoding of the same excerpt. A player button, playback for the user, transcript, waveform, process exit code or file path cannot prove hearing. Never upload a test clip to discover capabilities.
2. **Use measurements where hearing fails.** If no audio input exists, or the local retry still returns only text or metadata, use `--hearing unavailable` for that file. Record the reason once. A missing stream, a silent passage, unrun speech detection and inaccessible media are distinct. None implies an instruction to discard source sound.
3. **Handle partial access.** Preserve only the intervals actually heard. For any gaps in the required review, retry where possible, otherwise measure and list the gaps. Recheck changed files, even under the same name. Reference, user footage, isolated tracks, earlier edits and both encoded masters have independent evidence. Never carry hearing across revisions or agents. Treat inherited notes as context.

| Stage | With actual listening | Without actual listening |
| --- | --- | --- |
| Reference | Verify identity. For a registered clip hear all ten seconds and record distinctive traits and the change point. | Use the verified eight-trait profile or authorized notes. For accessible audio, `python scripts/cue.py profile FILE` provides tempo hypotheses, two-second RMS, brightness and bass share. Leave missing traits unknown. |
| Direction | Compare sound to the image, dialogue, pauses and motion. | Inspect the picture, supplied timings and measured dynamics. Label interpretations as proposals. Preserve uncertain speech. |
| Production | Apply the full listening and creative challenge in [production](production.md) and SKILL.md. Compare each revision at matched loudness. | Retain the same creative tests. Inspect planned returns, instrumentation changes, cue offsets, pauses and dialogue overlap. Verify encoded levels, true peaks, stereo, masking, transitions and timing from available reports. Treat findings as risk flags. Never certify memorability, feel, clarity or instrument isolation by statistics. |
| Delivery | Record source hashes, intervals, observations and fixes for each reviewed file. | Report technical results independently. Supply precise review times and what to check for the opening, handoffs, ending, any dialogue or WARN and unresolved creative checks. Deliver technically verified work when in scope, with listening pending. |

A technical FAIL still needs correction. If a required measurement fails, report it as unavailable. Never invent a pass. If the user explicitly requires completed listening, keep that requirement open until someone actually reviews it.

## Record evidence

Keep a project-local `review.json` beside the technical audit with the job, blockers, per-file route, actual observations, limitations, and review times still needed. Keep the original machine verdict intact. The helper is offline and read-only. It validates reported coverage, cannot detect hearing on its own, and never marks a job approved.

```sh
python scripts/route.py review --media out/full.mp4 --media out/music.mp4
python scripts/route.py review --media out/full.mp4 --hearing unavailable
python scripts/route.py review --media out/full.mp4 --evidence heard.json
```

Use the first call to get each file's SHA-256. In a trusted project-local `heard.json`, key each array of `[start_s, end_s, observation]` rows by that full digest. Only enter real observations. A new digest has no evidence. For a file with partial coverage, use the reported intervals and apply the current review_unheard route to the remaining required windows. The helper reports whole-file coverage only for continuous reviewed time to the probed end. Shorter coverage may still satisfy a targeted review. Check the required windows explicitly. Without a shell, keep the same record manually, mark unknown digests and never reuse unverified evidence.
