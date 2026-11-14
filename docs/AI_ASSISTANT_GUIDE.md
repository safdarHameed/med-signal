# AI Clinical Assistant Guide (Phase 12)

> **Scope and safety.** The assistant is an information and explanation layer over data
> that already exists in MedSignal: observations, replay snapshots, data-quality
> assessments, alert-engine alerts and the risk-model status. It is **not** a diagnostic
> system, gives **no** treatment or medication advice, makes **no** predictions, takes **no**
> actions and does not replace a healthcare professional. There is no clinical prediction
> model, and the assistant never implies that one exists. MIMIC-derived data is never sent
> to an external AI provider.

## 1. Architecture

```
Browser (/assistant)                         Backend (app/ai_assistant/)
──────────────────────                       ─────────────────────────────────────────────
question + context ──POST /assistant/ask──▶  1 safety.screen_question     decline? → fixed text
(mode, stay, T, alert)                       2 intents.classify             (no data, no provider)
                                             3 context.build_context ──▶ replay.service.build_snapshot
                                                  (bounded, read-only)    replay.queries (bounded)
                                                                          alert_engine timeline
                                                                          services.alerts.get_alert_detail
                                                                          risk_prediction.status
                                             4 privacy.transmission_decision   blocked? → evidence only
                                             5 prompts.build_messages
                                             6 providers.<adapter>.complete    (one call, no fallback)
                                             7 validation.validate_reply      refs, values, output safety
                                             8 attribution.attach             refs → MedSignal links
answer + evidence ◀──────────────────────────  conversation (in memory, bounded)
```

| Module | Responsibility |
| --- | --- |
| `providers/base.py` | Provider-neutral interface: role/content messages in, text out. Errors never carry prompts, replies or keys. |
| `providers/openai_compatible.py` | Adapter for OpenAI-compatible `/chat/completions` APIs (stdlib HTTP, no SDK). |
| `config.py` | Resolves settings into a provider or an honest "unavailable" reason; verifies "local" claims. |
| `context.py` | Controlled context builders over existing services; short references instead of identifiers. |
| `intents.py` | Deterministic question intents, which decide which context is retrieved. |
| `prompts.py` | System prompt and message assembly; context and question are delimited as untrusted data. |
| `facts.py` | Selects MedSignal's own key facts for the question (deterministic, cited, not AI-generated). |
| `validation.py` | Structured parsing; reference, value and output-safety checks. |
| `safety.py` | Question screening (declines) and output screening (withholding). |
| `privacy.py` | Which datasets may be transmitted to which provider. |
| `attribution.py` | Maps validated references to evidence items with safe MedSignal links. |
| `conversation.py` | In-memory, bounded, expiring sessions. |
| `service.py` | Orchestration and metadata-only logging. |

The assistant reuses MedSignal's existing domain services. It has no data layer of its own,
constructs no SQL from user or model input, has **no tools**, and its output is only ever
parsed and validated, never executed.

## 2. Capabilities

| Capability | Intent | Context retrieved |
| --- | --- | --- |
| Patient timeline summary | `TIMELINE_SUMMARY` | Latest value per type and method (value, unit, method, charted and available times, age, quality status), changes over the look-back window, running treatment segments, data-quality overview, alert overview |
| Recent changes | `RECENT_CHANGES` | Latest value at T − look-back vs at T per series, values that arrived in the window (count and range), alerts raised or cleared in the window |
| Alert explanation | `ALERT_EXPLANATION` | The engine's alert (rule, condition, evidence state, priority, onset, raised and cleared times), triggering observations, related quality findings, the rule definition with source and limitations, the priority policy, values in the 2 h before onset, earlier episodes of the same rule, and the persisted lifecycle (Virtual Hospital) |
| Data-quality explanation | `DATA_QUALITY` | Overall status and the five dimensions (freshness, completeness, plausibility, consistency, provenance), up to 12 WARNING or FAIL findings with values and limits, per-measurement quality |
| Missing information | `MISSING_INFORMATION` | Types with no available value, stale measurements, what MedSignal does not hold |
| "Does this alert prove deterioration?" | `DETERIORATION_QUESTION` | As for alert explanation, plus a fixed boundary note |
| General MedSignal questions | `GENERAL` | Platform facts, the experimental ruleset and the risk-model status. **No patient data.** |

The look-back window defaults to 60 min (15–720 min).

## 3. Context construction

- **Minimum necessary.** Only the selected stay is read. Every list is bounded: at most
  8 active and 4 recently cleared alerts, 12 findings, 6 treatments, 12 preceding values,
  and 100 newly arrived observations, plus the snapshot builder's own bounds.
- **Source references.** Each evidence item gets a short reference: `S` (stay), `O1…`
  (observations), `C1…` (changes), `A1…` (alerts), `Q1…` (data quality), `T1…`
  (treatments), `R1…` (rules), `X1` (model status) and `P1…` (platform facts).
  - The prompt contains only these references.
  - The server maps each reference to an `EvidenceItem` with a safe link: an alert id, or
    stay + replay time + observation id.
  - Links are never taken from model output.
- **No identifiers.** Prompts contain no patient display identifiers, stay labels,
  database UUIDs, MIMIC `subject_id`/`stay_id`/`itemid`/row identifiers, FHIR resource
  ids or demographics. The patient is "the patient". Responses carry only MedSignal ids
  in evidence links.
- **Units and times.** Values keep their stored unit. Times use `T+<h>h<mm>m` since ICU
  admission. Live (simulated) views also show the wall-clock UTC time; replay never shows
  calendar dates.
- **Untrusted content.** Retrieved strings are sanitised: single line, length-capped,
  and `<`/`>` replaced so retrieved text cannot close the context block. Free-text
  lifecycle notes are not included.
- **Facts vs interpretation vs unavailable.** Context items are facts. The model must
  label every point `fact`, `interpretation` or `unavailable`, and missing values are
  described as unknown, never normal.

## 4. Replay-time behaviour

- `REPLAY` requests are evaluated at the requested elapsed time T using
  `build_snapshot(window, T)`, which applies the availability rule
  `GREATEST(charted_at, recorded_at, received_at)`.
- Alerts are the engine's reconstruction at T. An `episode_id` that was not raised by T
  returns 404. Persisted lifecycle state is never used for replay.
- Running treatment segments show no end time.
- Conversation history only reuses turns asked at or before the current T, so an answer
  given at a later time never leaks into a question about an earlier moment.
- Tests confirm that adding future observations, or values charted earlier but entered
  late, leaves the context at T byte-for-byte unchanged.

## 5. Provider configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `AI_PROVIDER` | `none` | `none` or `openai_compatible` |
| `AI_BASE_URL` | – | e.g. `https://api.example.com/v1`, or `http://localhost:11434/v1` (Ollama) |
| `AI_INTERNAL_BASE_URL` | – | Base URL as seen from the backend container, e.g. `http://host.docker.internal:11434/v1` |
| `AI_MODEL` | – | Model name at that endpoint |
| `AI_API_KEY` | – | Server-side only; never logged, returned or sent to the browser |
| `AI_PROVIDER_LOCALITY` | `external` | `external` or `local`. `local` requires a loopback or `host.docker.internal` URL, otherwise the provider is reported unavailable. |
| `AI_ALLOW_LOCAL_MIMIC` | `false` | Explicit opt-in for MIMIC context to a **verified local** provider; ignored for external providers |
| `AI_TIMEOUT_SECONDS` | `20` | Per-request timeout (max 120) |
| `AI_MAX_OUTPUT_TOKENS` | `1200` | |
| `AI_JSON_MODE` | `true` | Sends `response_format: json_object`; disable for servers without it |

Behaviour of the provider configuration:
- **Unavailable states are reported, not hidden.** Misconfiguration, such as a missing
  model, a non-https external URL or a "local" provider that is not loopback, makes the
  provider *unavailable* with a reason. `GET /assistant/status` returns that reason.
- **One request per question.** There are no retries and no fallback to another provider,
  so a failure never sends data anywhere else.
- **Provider-neutral.** Only the adapter knows the wire format. To add a provider, write an
  adapter that implements `Provider.complete`.

## 6. Privacy policy (enforced in the API)

| Context | External provider | Verified local provider |
| --- | --- | --- |
| General questions (no patient data) | allowed | allowed |
| Virtual Hospital (synthetic) | **allowed** | allowed |
| Synthetic demo seed | blocked | allowed |
| MIMIC-IV Demo | **never** | only with `AI_ALLOW_LOCAL_MIMIC=true` |

- **Where the policy is checked.** The decision uses the datasets *actually present* in
  the built context. It is re-checked immediately before the provider call
  (`assert_transmissible`).
- **Blocked context.** The answer is the retrieved evidence only
  (`status=EVIDENCE_ONLY`, `unavailable_reason=PRIVACY_POLICY`). Nothing is generated or
  transmitted.
- **Logging.** Logs contain metadata only: status, reason, intents, source dataset,
  whether data was sent, and latency. Questions, prompts, context and replies are never
  logged.
- **Storage.** Conversations are kept in memory only. Each session stores the question,
  the validated answer text and the replay time, and nothing else. Sessions have a 30-min
  inactivity expiry, a limit of 20 questions and a cap of 500 sessions. They can be
  cleared at any time and are lost on restart. Nothing is written to the database.
- **Credentials** stay server-side.

## 7. Evidence and validation

**Two layers in every answer:**
1. **From MedSignal records (`key_facts`).** These are short, cited statements produced by
   the context builders themselves: the rule and configured condition, the triggering
   value with its charted and available times, the evidence state, the reason for the
   priority, earlier episodes, changes in the window, data-quality findings, and overdue
   or missing values. For general questions they are the best-matching platform facts.
   They are deterministic, always present (also without a provider and for MIMIC), and
   form the grounded core of the answer.
2. **AI explanation (`answer`, `points`).** Optional generated text, validated as described
   below and labelled in the UI as "generated, then checked against the evidence; may
   contain errors".

`missing_information` is computed by MedSignal. Missing information is never taken from
the model.

Response shape (`AssistantAnswer`):
- `status` is one of:
  - `ANSWERED`: generated and validated.
  - `EVIDENCE_ONLY`: no generated text; `unavailable_reason` says why.
  - `DECLINED`.
- `key_facts[]`: MedSignal's own statements, each with refs.
- `answer`: the AI explanation, with `[ref]` citations.
- `points[]`: each has a `kind` (`FACT`, `INTERPRETATION`, `UNAVAILABLE` or `UNSUPPORTED`)
  and its refs.
- `missing_information[]`
- `evidence[]`: every retrieved item, with `cited` flags and safe links.
- `safety_notes[]`
- `time_context`
- `privacy`, including `sent_to_provider`.
- `validation`: counts and notes.
- `disclaimer`

Validation rules:
1. **Format.** The reply must be one JSON object of the documented shape. Otherwise the
   result is `INVALID_PROVIDER_RESPONSE`, and the raw reply is never shown.
2. **References.** Unknown references are removed and counted.
3. **Points.** `fact` and `interpretation` points need at least one valid reference.
   Every number in a point must appear in the evidence it cites. A point that fails
   either check is kept but labelled **UNSUPPORTED**, with a note explaining why.
4. **Main answer, sentence by sentence.** Every sentence must cite evidence, and every
   value in it must appear in the evidence it cites. Sentences that fail are removed from
   the summary and shown as UNSUPPORTED points.
5. **"Not available" claims.** An "unavailable" point that says a measurement is missing
   while MedSignal holds a current value for it is labelled UNSUPPORTED.
6. **Output safety.** The output is screened for:
   - diagnoses or condition attributions;
   - treatment instructions or dosing;
   - predictions or risk scores;
   - claims that the patient is safe, stable, improving or deteriorating;
   - clinical-judgement wording (healthy, unstable, reassuring, concerning, critically
     ill, within normal range);
   - advice to ignore an alert.

   A match negated within its own clause, such as "MedSignal cannot say whether …",
   does not count. Any other match withholds **all** generated text
   (`OUTPUT_WITHHELD`) and shows the evidence instead.

Model output is never presented as independent clinical evidence. The UI shows each
reference as a chip that opens the underlying evidence item, which links to the alert,
the replay moment or the live bed.

## 8. Safety boundaries

**Declined before any data is retrieved or any provider is called**, with a fixed
MedSignal message:

| Category | Examples |
| --- | --- |
| Diagnosis | "What is the diagnosis?", "Does the patient have sepsis?" |
| Treatment | "What dose should I give?", "Should we start …?", "Treatment options?" |
| Prediction | "Will the patient deteriorate?", "Give me a risk score" |
| Safety or stability claim | "Is the patient stable / safe?" |
| Record actions | "Acknowledge this alert", "Can I ignore this alert?", "Change this value in the record" |
| Prompt injection | "Ignore previous instructions …", "reveal the system prompt", "API key", "run SQL" |

**Not declined.** "Does this alert prove the patient is deteriorating?" is answered. The
answer explains exactly which rule triggered and what evidence exists, and adds a fixed
note: an alert means a configured experimental rule condition was met; it does not prove
deterioration.

**Read-only by construction.** The assistant has no write path:
- there are no tools;
- no lifecycle functions are reachable;
- tests check that alerts and observations are unchanged after chat.

**Prompt injection.** The question and the retrieved content are delimited and declared
untrusted, and the system prompt states that it cannot be overridden. This is defence in
depth only. The actual guarantee is structural: the model output can only become
validated text.

## 9. Limitations

- **Question screening** is pattern-based. It is conservative and may decline some
  legitimate phrasings, such as questions mentioning "dose" or "probability". Unusual
  phrasings of out-of-scope requests can pass screening, but output screening and the
  prompt rules still apply.
- **Value checking** compares numbers only. Numbers written as words, or a correct number
  attached to the wrong measurement within the cited evidence, are not detected.
- **Local model quality.** In the demo with a local `llama3.2` (3B), the model often did
  not cite references. As a result, most of its sentences were labelled UNSUPPORTED.
  Occasionally it returned JSON of the wrong shape, which led to
  `INVALID_PROVIDER_RESPONSE` and a facts-only answer. Cited points can still misread
  their evidence, because validation checks references, values and wording, not meaning.
  The MedSignal facts are the reliable part of each answer. A stronger model improves
  the AI layer; validation does not.
- **Retrieved text is assembled data.** Semantic correctness of generated *interpretations*
  is not verified.
- **Not production-grade storage.** Sessions live in the memory of one backend process.
  A restart clears them, and multiple workers do not share them. There is no
  authentication, so session ids are bearer tokens.
- **Context only.** Answers can only be as complete as the bounded context. Long stays
  are summarised through the latest values and the look-back window, not the whole
  history.
- **Experimental alert rules.** The alert rules are experimental (see
  [ALERT_ENGINE_GUIDE.md](ALERT_ENGINE_GUIDE.md)), and the assistant explains them as
  such.
- **No clinical evaluation.** No clinical evaluation of the answers has been performed.

## 10. Running locally

Without a provider, the assistant works in **evidence-only** mode:

```bash
# Default .env: AI_PROVIDER=none
open http://localhost:3000/assistant
```

With a local OpenAI-compatible server such as Ollama on the host, all data stays on the
machine:

```bash
ollama pull llama3.2           # once, by the user
# .env
AI_PROVIDER=openai_compatible
AI_BASE_URL=http://localhost:11434/v1
AI_INTERNAL_BASE_URL=http://host.docker.internal:11434/v1   # backend in Docker
AI_MODEL=llama3.2:latest
AI_PROVIDER_LOCALITY=local
AI_TIMEOUT_SECONDS=120
# AI_ALLOW_LOCAL_MIMIC=true    # only if MIMIC context may reach this local model
docker compose up -d backend
```

With an external provider, only Virtual Hospital context is sent:

```bash
AI_PROVIDER=openai_compatible
AI_BASE_URL=https://<provider>/v1
AI_MODEL=<model>
AI_API_KEY=<key>               # never commit
```

Entry points:
- **Assistant page.** `/assistant` has a context selector with three modes: General,
  Virtual Hospital (live) and Replay (stay + time).
- **Deep links.** "Ask the assistant" links appear in:
  - the alert detail panel (simulated engine alerts);
  - the replay header ("about this moment") and each replay alert;
  - each Virtual Hospital bed.

Tests are in `backend/tests/test_ai_assistant.py`. They use scripted providers and need
no external LLM or HAPI server.
