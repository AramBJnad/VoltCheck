# Site Visit Copilot: System Architecture

Architecture for the Reonic track app. The engineer uploads a site visit (meeting transcripts and photos), the app fills the chosen checklist with verdicts and evidence, and anything still missing can be requested from the homeowner. Their answers flow back through the same pipeline.

Built on:
- [checklist.types.ts](checklist.types.ts): the checklist structure. It's the contract, and nothing here deviates from it.
- [checklist.example.en.json](checklist.example.en.json): the default `h360Offer` template.
- [transcript-*.json](transcript-1.json): the transcript format.
- [CONTEXT.md](CONTEXT.md): task, output format, goals, domain tips, judging.
- [CHECKLIST_REPORT.md](CHECKLIST_REPORT.md) and [TRANSCRIPT_MAPPING.md](TRANSCRIPT_MAPPING.md): pipeline lessons and test ground truth.

Constraint: **Gemini models only** for vision, language and test-data generation.

Scope now: **transcripts + photos.** Voice memos are a later feature (§14).

---

## 1. Overview

```mermaid
flowchart LR
  subgraph IN[1 · Intake]
    F[Visit form<br/>checklist type + template<br/>visit details]
    T[Transcript JSON]
    P[Photos]
  end
  subgraph PIPE[2 · Pipeline]
    S0[S0 Validate & normalise]
    S1[S1 Compile checklist]
    S2[S2 Photo triage]
    S3[S3 Transcript understanding]
    S4[S4 Fact fusion & conflicts]
    S5[S5 Fill items]
    S6[S6 Visibility, status, completion]
    S7[S7 Flags]
    S8[S8 Homeowner requests]
  end
  subgraph OUT[3 · Review]
    R1[Action list<br/>sorted by urgency]
    R2[Checklist view<br/>template order]
    R3[Export JSON]
  end
  H[Homeowner portal<br/>upload / answer]

  F --> S0; T --> S0; P --> S0
  S0 --> S1 --> S5
  S0 --> S2 --> S4
  S0 --> S3 --> S4
  S4 --> S5 --> S6 --> S7 --> S8
  S7 --> R1 & R2 & R3
  S8 -- engineer approves --> H
  H -- new evidence --> S0
  R1 -- engineer edits --> S6
```

**Design principles** (CONTEXT.md §9 rewards these):
1. **Separate steps, not one big prompt:** sort photos, extract facts, cross-check, fill, decide status.
2. **The model proposes, code decides.** Gemini extracts and suggests. Deterministic code checks every answer against `checklist.types.ts` and computes status, visibility and completion.
3. **Everything is grounded.** No value without evidence: a photo, a transcript segment, a homeowner upload or an engineer edit.
4. **Template-driven.** Nothing is hard-coded to the example's block or segment names, since names and options are free per installer (`name: string` at types.ts:16, 26).

---

## 2. Inputs: what the user enters

### 2.1 Screen 1: New visit form (engineer)

| Field | Input | Required | Rules / source |
|---|---|---|---|
| **Checklist type** | Dropdown with the 9 values of `ChecklistParentType` | ✔ | types.ts:195–204. Values exactly as written (`h360Request` … `electricalInstallation`) |
| **Checklist template** | JSON upload, or "Use example" | ✔ | Must validate against `Checklist` (types.ts:5–12) **and** `template.type === selected type`. "Use example" loads `checklist.example.en.json`, offered only when type = `h360Offer` (the only example in the folder) |
| Template name | Text, prefilled from `template.name` | – | `name?` is optional (types.ts:7) |
| Visit reference | Text | ✔ | Internal id/label for the project |
| Visit date | Date | ✔ | Used to resolve "in 4-6 months" style answers |
| Engineer name | Text | ✔ | Recorded as the author of edits. Signatures stay manual |
| Homeowner name | Text | – | Shown in the portal. Never sent to Gemini unless needed |
| Homeowner contact | Phone and/or email | – | Only for sending requests (§9) |
| Scope hint | Checkboxes: PV · Heat pump · Battery · Wallbox · "detect from conversation" (default) | – | Overrides scope detection (e.g. HP-only visit → PV items `not_applicable`) |
| **Transcript(s)** | JSON upload, 1..n | ✔ (≥1) | Must match the format `{meetingName, segments:[{timeSeconds, speaker, text}]}` (transcript-1.json) |
| **Photos** | Multi-upload, any order and quality | ✔ (≥1) | JPEG/PNG/HEIC. Duplicates removed by hash |
| Extra notes | Free text | – | Treated as an "engineer statement" source |

### 2.2 Inputs during review
- **Edit an item**, using a control that matches its type:
  - Radio: pick one of the item's `parts`, or none.
  - Checkbox: tick any of its `parts`.
  - Freetext: Markdown text.
  - Image: drag photos in or out of slots.
- **Mark an item not applicable**, with a reason.
- **Resolve a conflict:** pick a side or enter a value.
- **Add photos or transcripts** at any time, which triggers an incremental re-run (§10).
- **Approve or edit the homeowner request list** before it's sent.
- **Signatures:** captured in the UI by a person, never by the app (types.ts:142 *"Never derived from collected data"*).

### 2.3 Homeowner portal inputs (§9)
Per request: a photo upload (into a specific slot), a choice from the item's options, or a short text answer.

---

## 3. Architecture components

| Component | Tech (hackathon-sized) | Job |
|---|---|---|
| Web app | Plain HTML/JS served by the API, no build step (no Node toolchain on the build machine) | Visit form, review screens, homeowner portal |
| API | Python FastAPI + Pydantic models mirroring `checklist.types.ts` (a test checks the enums against the .ts file) | Uploads, runs, edits, requests |
| Pipeline worker | Python, background tasks (no queue infra) | S0–S8. Each stage is a pure function, results cached per input hash |
| Gemini client | `google-genai` SDK, one `models.yaml` config | All model calls, with structured output (JSON schema) on every call |
| Storage | SQLite + local file store (`/data/visits/<id>/…`) | Visits, uploads, runs, results. CONTEXT.md §12: *"Don't over-invest in infrastructure."* |
| Messaging (optional) | Copy-link by default. SMS/email adapter later | Delivers homeowner request links |

---

## 4. Data contracts

### 4.1 Checklist: `checklist.types.ts`, unchanged
- Use it as-is in the frontend.
- In the backend, mirror it as Pydantic models: `Checklist`, `ChecklistBlock`, `ChecklistSegment`, the union of 11 items, `CheckboxPart`, `RadioPart`, `ImagePart`, `ConditionalAction`.
- Reject templates that break the documented rules:
  - item and part `id`s unique within the checklist (types.ts:52);
  - `maxAttachments` between 1 and 50 (types.ts:124);
  - conditions point only **backwards**: a block to an earlier block, a segment to an earlier segment of the same block, an item to an earlier item of the same segment (types.ts:19, 29, 55);
  - a condition's `itemId` points to a Checkbox or Radio item and `partId` to one of its parts (types.ts:71–74);
  - `PlannedLayout`, `Datasheets`, `ComponentList` and `CircuitPlan` appear only when `type === "h360Installation"` (types.ts:8–9).

### 4.2 Transcript (normalised)
```ts
type Transcript = {
  sourceId: string;                    // file id
  kind: "meeting" | "homeowner_answer" | "engineer_note";   // "voice_memo" added later (§14)
  meetingName?: string;
  segments: { index: number; timeSeconds: number; speaker: string; text: string;
              role?: "consultant" | "homeowner" | "other_person" | "media" | "unknown" }[]; // role added in S3
};
```

### 4.3 Evidence
```ts
type Evidence =
  | { type: "photo"; photoId: string; file: string; region?: [x: number, y: number, w: number, h: number]; observation: string }
  | { type: "transcript"; sourceId: string; segment: number; timeSeconds: number; speaker: string; quote: string }
  | { type: "homeowner"; requestId: string; photoId?: string; answer?: string }
  | { type: "engineer"; userName: string; at: string; note?: string };
```

### 4.4 Item result (CONTEXT.md §6 format, extended to fit the types file)
```ts
type ItemStatus = "filled" | "missing" | "conflict" | "needs_human" | "not_applicable" | "hidden";
type ItemResult = {
  itemId: string;                      // ChecklistItem.id
  itemType: "Radio" | "Checkbox" | "Freetext" | "Image";      // only fillable types get results
  value:
    | { partId: string | null }                         // Radio: exactly one RadioPart.id or none
    | { partIds: string[] }                             // Checkbox: subset of CheckboxPart.id
    | { text: string }                                  // Freetext: Markdown
    | { slots: Record<string /*ImagePart.id*/, string[] /*photoIds*/> }; // Image
  status: ItemStatus;
  slotStatus?: Record<string, ItemStatus>;   // Image: each slot is its own task (types.ts:110)
  partStatus?: Record<string, ItemStatus>;   // Checkbox: each box is its own task (types.ts:80)
  confidence: number;                  // 0..1
  evidence: Evidence[];
  alternatives?: { value: ItemResult["value"]; evidence: Evidence[] }[];  // the other side of a conflict
  note?: string;                       // one line, shown to the engineer
  source: "pipeline" | "engineer";     // engineer edits are pinned (§10)
};
```
Why `not_applicable` and `hidden` are added to CONTEXT.md's four statuses:
- **`not_applicable`:** types.ts:90, 98, 122 and 134 allow required tasks to be "marked not applicable".
- **`hidden`:** conditions can hide items, and "hidden elements are not filled out" (types.ts:61).

### 4.5 Run output (what the UI and the export read)
```ts
type RunOutput = {
  visitId: string; runId: string; checklistType: ChecklistParentType; templateHash: string;
  items: Record<string /*itemId*/, ItemResult>;
  segments: { blockIndex: number; segmentIndex: number; visible: boolean;
              requiredTasks: number; doneTasks: number; readyToSign: boolean; blockers: string[] /*itemIds*/ }[];
  flags: { id: string; level: "high" | "medium" | "low"; text: string; itemIds: string[]; evidence: Evidence[] }[];
  requests: HomeownerRequest[];
  photos: { photoId: string; file: string; category: string; quality: QualityReport; assignedTo: string[] /*partIds*/ }[];
};
```

---

## 5. Model selection (Gemini only)

Model IDs come from the Gemini API models page as read on 2026-11-28. Keep them in `models.yaml`, because the lineup changes: `gemini-2.5-pro` and `gemini-2.5-flash` are deprecated and re-routed from 1 Dec 2026, so don't use them.

| Role | Model | Why | Fallback |
|---|---|---|---|
| **Photo triage** (S2): classify, quality, OCR, slot candidates. Many calls, run in parallel | `gemini-4-hydrogen` | Multimodal, fast, the page names it for new projects | `gemini-3.5-flash-lite` (stable, cheapest) |
| **Second look** on critical photos (meter cabinet, roof/tiles, nameplate, meter display) or confidence below 0.7 | `gemini-4-argon` | Efficient reasoning model, better at fine visual judgement (screw fuses, fibre cement) | `gemini-3.8-flash` (stable) |
| **Transcript understanding** (S3): roles, scope, facts, photo manifest. ~30 min, ~300 segments | `gemini-4-argon` | Long context plus reasoning about self-corrections and guesses vs measurements | `gemini-3.8-flash` |
| **Fact fusion and item filling** (S4–S5): conflicts, option mapping | `gemini-4-argon` | Reasoning, and must respect enum-constrained output | `gemini-3.8-flash` |
| **Checklist compiler** (S1): canonical facts, "who can answer", per **template**, cached | `gemini-4-carbon` | Strongest reasoning. Runs once per template, so cost doesn't matter | `gemini-4-argon` |
| **Homeowner request wording** (S8) | `gemini-3.5-flash-lite` | Short text, cheap | `gemini-4-hydrogen` |
| **Test data: photos** | `gemini-3-pro-image` (Nano Banana Pro) | Realistic, controllable site photos for golden cases | `gemini-3.1-flash-image` |
| **Evaluation judge** (free-text answers only) | `gemini-4-carbon` | Compares Freetext answers to the golden answers | – |

Rules for every call:
- **Structured output**, using a JSON schema with `enum` wherever a value must be a part id. The Gemini structured-output docs support `enum` for this.
- Those docs also warn that very large schemas may be rejected, so **batch per segment**, not per checklist.
- Temperature 0 for extraction and filling.
- Every response is validated again in code. An invalid response is retried once, then the item becomes `needs_human`.
- The models page shows no stable or preview label for the Gemini 4 family, so keep the stable 3.x fallbacks wired up.

---

## 6. Pipeline stages

### S0 · Validate & normalise (code only)
- Validate the template (§4.1) and the transcript JSON. Hash every upload, since re-runs reuse results by hash.
- Photos: strip GPS EXIF (privacy), keep the capture time, make thumbnails, remove duplicates.

### S1 · Compile the checklist (code, plus `gemini-4-carbon` once per template)
Deterministic part:
1. Walk blocks → segments → items in display order (types.ts:3 *"Every array is in display order"*).
2. Build **targets**:
   - Radio: one target per **item**.
   - Checkbox: one target per **part**.
   - Image: one target per **slot**.
   - Freetext: one target per **item**.
3. Skip `Title`, `Signature` and the 4 display-only types. Keep `Description` text as context.
4. Strip Markdown and `<mark>` from descriptions for prompts, but keep the original for display.
5. Build the **condition graph** (types.ts:63–76).

LLM part, cached by template hash:
- **Canonical facts:** group duplicate items that ask for the same thing. In the example, DOB, meter number, § 14a and control box appear in both grid-operator blocks (CHECKLIST_REPORT.md §4.1), so one fact fills all of them.
- **Who can answer** each target: `photo` · `conversation` · `homeowner` · `planner_only`. For example, § 14a module and control box are `planner_only` unless they come up in conversation.
- **Description hints:** e.g. "Photo of the service connection box" asks for the *closed* box with the sticker visible (example.json:916).
- **The engineer can review and edit the compiled map.** For the example template it's checked by hand once.

### S2 · Photo triage (`gemini-4-hydrogen`, escalate to `gemini-4-argon`)
One call per photo, run in parallel. Input: the photo plus the compiled list of image slots `{partId, item title, slot title, slot description}`. Output schema:
```json
{ "category": "roof | roof_tile | meter_cabinet | meter | service_connection_box | heating_system | nameplate | indoor_location | wall_penetration_inside | wall_penetration_outside | outdoor_location | scaffolding_area | solar_thermal | document | other",
  "slotCandidates": [{ "partId": "<enum of ImagePart ids + 'none'>", "confidence": 0.0 }],
  "quality": { "blurry": false, "reflection": false, "tooDark": false, "obstruction": false, "notes": "" },
  "readings": { "meterNumber": null, "reading_1_8_0": null, "reading_2_8_0": null, "nameplate": { "make": null, "year": null, "powerKw": null } },
  "observations": [{ "fact": "tile_type", "value": "Frankfurt pan tile", "confidence": 0.9, "region": [0,0,0,0] }],
  "riskCues": ["screw_fuses", "wooden_board", "no_free_meter_space", "corrugated_fibre_cement", "chimney", "skylight", "dormer", "satellite_dish", "existing_pv", "existing_solar_thermal", "existing_wallbox"] }
```
- One photo may match several slots, and each slot takes at most `maxAttachments` photos (types.ts:124).
- Only file types allowed by `allowedAttachmentType` go into a slot (types.ts:206). For `Image`, only images. A PDF power of attorney can only go into a `Both` slot.
- The quality results feed the **"Photo quality check"** checkbox (example.json:944). A box is ticked only if every assigned photo passes that check.

### S3 · Transcript understanding (`gemini-4-argon`)
Long-context call(s) per transcript, chunked by time if needed. Outputs:
1. **Speaker roles:** consultant, homeowner(s), other, **media**. The Transcript 2 testimonial video must be ignored.
2. **Scope:** PV / HP / battery / wallbox wanted, deferred or not wanted, with quotes. For example, Transcript 3: *"First the heating. The PV, I want to wait and see."*
3. **Facts:** `{factKey, value, kind: statement|estimate|measurement|document|observation|self_correction, speakerRole, segment, timeSeconds, quote}`. `factKey` comes from S1's canonical facts, and new keys are allowed for flags (e.g. `main_fuse_rating`).
4. **Photo manifest:** every "let me take a picture of…" moment `{what, segment}`, mapped to a slot. Used to detect announced photos that never arrived.

### S4 · Fact fusion & conflicts (code rules, `gemini-4-argon` for edge cases)
Merge photo facts and transcript facts per `factKey`. Resolution rules, from TRANSCRIPT_MAPPING.md §6 and CONTEXT.md §8:

| Situation | Winner | Status |
|---|---|---|
| Measurement vs estimate (7.40 m vs "ten, twelve") | measurement | filled, both shown |
| Document vs memory (roofer's invoice 35° vs "forty") | document | filled, both shown |
| Self-correction ("heat pump… sorry, oil heating") | last statement | filled |
| Later + specific vs earlier + vague (timeline) | later | filled, both shown |
| Expert vs homeowner (tile type) | expert, if a photo agrees | filled. If there's no photo: **conflict** |
| Photo vs homeowner statement disagree on a technical fact | photo | **conflict** (CONTEXT.md §8: a photo can mislead) |
| Two photos disagree | – | **conflict** |
| Only an unclear source | – | `needs_human`, low confidence |

### S5 · Fill items (`gemini-4-argon`, one call per segment)
- Input: the segment's targets (with option texts) plus the fused facts and their evidence.
- Output schema per item, generated from the template:
  - **Radio:** `partId` is an `enum` of that item's `RadioPart` ids plus `null`, so the model **cannot invent an option**.
  - **Checkbox:** `partIds` is an array with the same `enum`.
  - **Freetext:** a short Markdown `text`. `isSingleLine: true` means one line (types.ts:139).
  - **Image:** slots are taken straight from S2's assignments; there's no generation step.
- Every value cites evidence ids from S4.
- If no option fits (e.g. "mid-terrace" isn't a Property type option), the result is `needs_human` with the quote, never a forced match.

### S6 · Visibility, status, completion (code only)
1. **Visibility**, in display order. For each block, then segment, then item with a `conditionalAction`:
   - The condition holds when the referenced part's filled state equals `filled`.
   - `show`: visible only if the condition holds. `hide`: hidden while it holds.
   - A hidden block hides its segments and items. A hidden item's parts count as **not filled** (types.ts:59–75).
   - Hidden items get `hidden` and are excluded.
2. **Status per task:**
   - Radio and Freetext: one task per item.
   - Checkbox: one task per part. Image: one task per slot.
   - Signature: one task per item, always left for a human.
3. **Not applicable:** comes from scope (a deferred product line) or a "No" answer that makes a dependent item meaningless. Example: solar thermal "No" makes the solar-thermal photo not applicable.
4. **Segment completion:** ready to sign when every *required* task is done or marked not applicable (types.ts:24, 90, 98, 122, 134). Each blocking `itemId` is listed.
5. **Locks:** a signed `Signature` with `locksSegment: true` locks the segment (types.ts:147). After that, re-runs never change its items.

### S7 · Flags (code rule pack, using facts from S2–S5)

| Flag | Trigger | Level |
|---|---|---|
| Possible asbestos | Corrugated fibre cement roof (tile type "Other" + `corrugated_fibre_cement`) | high |
| Meter cabinet replacement likely | Screw fuses, wooden board, no free meter space, or "Meter cabinet replacement = Yes/Not sure" | high |
| Main fuse unknown | Service box photographed closed, or no rating found | medium |
| Heat pump without hot water tank | Hot water = instantaneous only + heat pump in scope | medium |
| Access too narrow or low | Passage dimensions below the unit or tank size, or the conversation says so | medium |
| Outdoor unit close to neighbour | Distance `< 5 m` | high |
| Roof obstacles | Chimney, skylight, dormer, satellite dish | low |
| Existing systems | Existing PV/balcony PV, solar thermal, wallbox | medium |
| Announced photo missing | In S3's photo manifest but no matching photo | medium |
| Unreadable or bad photo | S2 quality fails on an assigned photo | low |
| Possible wrong house | Roof photos inconsistent, or the transcript says so (Transcript 1 18:51) | medium |

### S8 · Homeowner requests (code, plus `gemini-3.5-flash-lite` for wording)
- **Candidates:** `missing` or `needs_human` targets whose "who can answer" includes `homeowner` (from S1). Never `planner_only` items, never signatures, never bank data.
- **Request types:** **photo** (to a specific `ImagePart.id`), **choice** (the item's options) and **short answer**.
- **Instructions are built from the slot's own text.** For example, "Open meter cabinet", or "Photograph the closed service connection box. The PV system sticker must be visible."
- **Nothing is sent automatically:** the engineer reviews the list, edits it and approves it.

---

## 7. The homeowner loop

```mermaid
sequenceDiagram
  participant E as Engineer
  participant App
  participant G as Gemini
  participant H as Homeowner
  E->>App: approve request list
  App->>H: portal link (copy / SMS / email)
  H->>App: uploads photo / picks option / answers
  App->>G: S2 triage (new photos only) / S3 (answer text)
  App->>App: S4–S7 for affected facts only
  App->>E: diff: items changed, requests closed, new conflicts
  E->>App: accept / edit
```
- The portal uses a **tokenised link per visit**, with no login. Each request shows a short instruction and a single upload or answer control.
- New evidence enters **S0** as `kind: "homeowner_answer"` or homeowner photos. It is **re-run incrementally**:
  - only new photos go through S2;
  - S4–S7 only recompute the affected `factKey`s and their items.
- A request **closes itself** once its target becomes `filled` or `not_applicable`. If the new evidence disagrees with something, the item becomes a **conflict**; it is never silently overwritten.
- The engineer sees a **diff** of changed items before accepting.

---

## 8. Output: what the engineer sees

### 8.1 Action list (default view, sorted for the engineer)
Sort order:
1. 🚩 **High flags**: asbestos, meter cabinet, < 5 m.
2. ⚠️ **Conflicts**, each showing both sides with photo thumbnails and transcript quotes.
3. 🙋 **Needs human**, with the reason.
4. ❌ **Missing (required)**, which blocks a segment. Each has an "Ask homeowner" toggle.
5. ❌ Missing (optional).
6. 📷 Unassigned photos and announced-but-missing photos.
7. ✅ Filled, low confidence (below 0.7).

A top bar shows: segments ready to sign `x / y`, open requests, flags count.

### 8.2 Checklist view (template order)
- Blocks and segments in display order, with their `textColor` and `backgroundColor`.
- Each item is rendered by its type, with value, status chip, confidence, and evidence chips. Clicking a chip opens the photo (with region) or the transcript at that timestamp.
- Image slots show their photos, against `maxAttachments`.
- Title and Description are shown as-is. Signatures appear as empty sign-here boxes.
- Each segment footer shows `doneTasks / requiredTasks` and is marked ready to sign once complete.

### 8.3 Export
- `RunOutput` JSON (§4.5), keyed by item and part ids, so it maps one-to-one onto the Reonic template.
- A printable planner summary (HTML): flags, conflicts resolved, key facts.

---

## 9. Re-runs, versioning, engineer edits

- **Every run is versioned.** `runId` is derived from the template hash plus the input hashes.
- **Engineer edits are pinned** (`source: "engineer"`). Re-runs never overwrite them; if new evidence disagrees, the item shows a "new evidence disagrees" notice.
- **An edit triggers S6–S7 only:** visibility, status and flags. The S2/S3 caches stay.
- **Locked segments** (signed with `locksSegment: true`) are read-only until unlocked by re-signing.

---

## 10. Privacy & security

- **Personal data appears in the inputs:** names, DOB, addresses, phone numbers, photos of homes.
- **What goes to Gemini:**
  - only what each stage needs;
  - GPS EXIF is stripped before upload;
  - the **power of attorney** (*"IBAN, BIC, bank and account holder"*, example.json:932) is **never** sent to a model. It's stored and shown to humans only.
- **Logs** record ids and hashes, never quotes or values.
- **Portal tokens:** random, one per visit, they expire and can be revoked.
- **API tier:** use the paid Gemini API / Vertex tier for customer data, and check the data-use terms before using real data.
- **Security scan:** optional with Aikido (CONTEXT.md §10).

---

## 11. Testing & evaluation (CONTEXT.md §4, §9)

**Golden visits:**
- The 3 transcripts plus their expected answers from TRANSCRIPT_MAPPING.md, as `tests/golden/visit-N/expected.json`.
- Matching photos generated with `gemini-3-pro-image`, each with a known truth label.
- Deliberately planted cases:
  - asbestos roof;
  - old meter cabinet with screw fuses;
  - a photo vs transcript conflict;
  - a blurry meter photo;
  - an announced photo left out;
  - an HP-only visit, where PV should come out `not_applicable`.

**Metrics per run:**

| Metric | Measures |
|---|---|
| Choice accuracy | Radio/Checkbox part ids correct |
| Status accuracy | filled / missing / conflict / needs_human / not_applicable correct |
| Slot precision / recall | Photos in the right `ImagePart` |
| Conflict recall | Planted conflicts detected |
| Flag recall | Asbestos, cabinet, < 5 m, … detected |
| Freetext score | `gemini-4-carbon` judge vs the golden answer |
| Hallucinated values | Values with no evidence. Must be 0, enforced in code |

**Schema tests:** every `RunOutput` is validated against the template (part ids exist, `maxAttachments` respected, no values on Signature items).

**Second-checklist test** (CONTEXT.md §7, "any checklist"): load a differently structured template, e.g. a hand-made `electricalOffer` with a conditional item, and check that nothing breaks.

---

## 12. Build plan

| Phase | Scope | Hits |
|---|---|---|
| **MVP** | Visit form, S0–S6, checklist view, edits | Minimum goals 1, 2, 4 (CONTEXT.md §7) |
| **Core demo** | S7 flags, action list, conflicts UI, golden tests | Minimum goal 3, demo steps 1–4 (§9) |
| **Loop** | S8 + homeowner portal + incremental re-run | Stretch: "Ask for what's missing" |
| **Stretch** | Photo quality checkbox, second template | Stretch goals |

**Project layout:**
As built (see README.md):
```
app/main.py, config.py, db.py   FastAPI routes, .env settings, SQLite storage
app/checklist/                  model.py (contract), compile.py (S1), engine.py (S6)
app/pipeline/                   ingest, canonical, photos, transcript, fill, flags, requests, run
app/gemini/client.py            structured calls, cache, retries, fallback, dry run
app/static/                     engineer UI + homeowner portal (plain JS)
tests/                          unit tests + dry-run API test (golden visits: next step)
```

---

## 13. Assumptions & open questions

1. **Template source:** the checklist *type* is entered by the user, but the type alone doesn't define the checklist. Blocks, segments and options are free per installer (types.ts:16, 26). So the **template JSON is a required input** too, and its `type` must match the selected type.
2. **Only `h360Offer` has an example.** The other 8 types need user-supplied templates. The app validates them; it doesn't invent them.
3. **The meaning of the type prefixes** (`h360`, `b360`, `electrical`) isn't defined in the files. The app treats the type as a label, plus the one rule at types.ts:8–9.
4. **Gemini model IDs and stability:** checked on 2026-11-28. Recheck before the demo.

---

## 14. Later (not in the current scope)

**Voice memos (CONTEXT.md §7 stretch goal).** Not built now. How they plug in later, without changing the rest:
- **Intake:** an audio upload or in-browser recording on the visit form.
- **S0:** transcribe into the same `{timeSeconds, speaker, text}` segments, with `kind: "voice_memo"`. From there, S3–S8 treat them like any transcript.
- **Model, to recheck when built:** `gemini-3.5-transcribe`. Whether it returns speaker labels is unconfirmed; the fallback is `gemini-4-hydrogen` with audio input and a timestamp/speaker schema.
- **Test data:** `gemini-3.8-flash-tts` to turn the sample transcripts into audio.

**Sources for model choices:** [Gemini API models](https://ai.google.dev/gemini-api/docs/models) · [Structured outputs](https://ai.google.dev/gemini-api/docs/structured-output) · [Audio understanding](https://ai.google.dev/gemini-api/docs/audio) · [Gemini 3 developer guide](https://ai.google.dev/gemini-api/docs/gemini-3)
