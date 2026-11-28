# Checklist Report: example checklist and types

Covers [checklist.example.en.json](checklist.example.en.json) (the checklist the pipeline must fill) and [checklist.types.ts](checklist.types.ts) (the TypeScript types every checklist follows). It shows how the data is built, what each item needs, and what that means for the pipeline.

---

## 1. At a glance

| | |
|---|---|
| Checklist type | `h360Offer` (filled out at the offer stage) |
| Name | none (`name` is optional and missing here) |
| Blocks / segments / items | **4 / 9 / 76** |
| Items the pipeline fills | **55** (20 Radio, 3 Checkbox, 16 Freetext, 16 Image) |
| Items left to humans | 7 Signature |
| Display only | 12 Title, 2 Description |
| Conditional show/hide rules | **0** (the types support them, this example has none) |
| Separate "tasks" (what Reonic counts toward completion) | 71 (20 Radio + 10 Checkbox parts + 18 Image slots + 16 Freetext + 7 Signature) |

---

## 2. How the types work (`checklist.types.ts`)

### Tree
`Checklist → blocks[] → segments[] → items[] → parts[]` (parts only on Checkbox, Radio and Image). Every array is in display order.

### Item types

| Type | Fill with | Unit of work ("task") | Required flag lives on |
|---|---|---|---|
| `Radio` | exactly one part id | the whole item | the item |
| `Checkbox` | any set of part ids | **each part** | **each part** |
| `Image` | uploads per slot (part), up to `maxAttachments` (1–50) | **each slot** | **each slot** |
| `Freetext` | Markdown text; `isSingleLine` means a short answer | the whole item | the item |
| `Signature` | nothing: "never derived from collected data" | the whole item | the item |
| `Title`, `Description` | nothing (Description is useful context for prompts) | — | — |
| `PlannedLayout`, `Datasheets`, `ComponentList`, `CircuitPlan` | nothing, display only; **only in `h360Installation`** checklists | — | — |

The last four types aren't mentioned in CONTEXT.md. The "any checklist" stretch goal needs them, but only to skip them.

### Completion rules
- A segment completes once all of its required tasks are done **or marked not applicable**.
- A `Signature` with `locksSegment: true` locks the segment once signed. The copilot must not write into a locked segment.
- `signingPersonType`: `User` (the logged-in consultant), `Customer`, or `Other` (any person, name typed in).

**Consequence:** the output needs a **`not_applicable`** status. CONTEXT.md only lists filled, missing, conflict and needs human. For example, if the transcript says "no solar thermal system", the required solar-thermal photo slot should be marked not applicable, not missing.

### Conditions (`conditionalAction`)
- Available on blocks, segments and items: `show` (hidden unless the condition holds) or `hide` (hidden while it holds).
- The only condition is `partFilled`: is a given Checkbox/Radio part checked (or an Image slot uploaded)?
- References only point **backwards**: a block can reference an earlier block, a segment an earlier segment of the same block, and an item an earlier item of the same segment. Hidden items' parts count as not filled, and hidden elements aren't filled out.

**Consequence:** evaluate visibility in one pass in display order, and recompute it whenever a user correction changes an answer. A correction can show or hide later items.

### Checklist types (`ChecklistParentType`)
Three product lines (`h360`, `b360`, `electrical`) times three stages (`Request`, `Offer`, `Installation`), 9 values in all. The example is `h360Offer`. Per the comment at `checklist.types.ts:8–9`, the four display-only planning items occur only in `h360Installation` (not in `b360Installation` or `electricalInstallation`).

### Identifiers
Every item has an `id` that is unique within the checklist, and so does every part. **Key all output by item id and part id, never by title or option text.** Section 4 explains why.

---

## 3. The example checklist, segment by segment

Source for each field: what the pipeline will most likely use. 📷 photo, 💬 transcript, 🧑 human. **Req** means required.

### Block 1: PV (green)

**PV: Basic customer information**: all 💬
| Item | Type | Req | Options |
|---|---|---|---|
| Desired system size in kWp | Radio | ✔ | < 5, 5-7, 7-10, 10-15 kWp, As much as possible |
| Smart energy management wanted? | Radio | ✔ | Yes / No |
| When should the project be carried out? | Radio | ✔ | ASAP, 2-3, 4-6, 6-12 months |
| Competing offer received? | Radio | ✔ | Yes / No |
| Other customer wishes | Freetext | | |

**PV: Building and scaffolding**
| Item | Type | Req | Source |
|---|---|---|---|
| Listed building (heritage protection)? | Radio | ✔ | 💬 |
| Ownership | Radio | ✔ | 💬: Owner and primary residence / Owner only / Not the owner |
| Can scaffolding be put up? | Radio | ✔ | 📷 + 💬 |
| Scaffolding area (1 slot, max 10) | Image | ✔ | 📷 |
| More information about the building | Freetext | | 💬📷: good place for obstacles and access notes |
| Consultant's signature (locks) | Signature | ✔ | 🧑 |

**PV: Roof planning**
| Item | Type | Req | Source |
|---|---|---|---|
| Roof surfaces: *to cover* / *not to cover* (2 slots) | Image | ✔ ✔ | 📷: the pipeline must decide **which** roof faces get panels |
| Roof pitch | Freetext | | 💬📷 (estimate) |
| Tile type | Radio | ✔ | 📷: Beaver tail, Flat tile, Pantile, Frankfurt pan tile, Other |
| Photo of a roof tile (close-up) | Image | ✔ | 📷 |
| Consultant's signature (locks) | Signature | ✔ | 🧑 |

**PV: Meter cabinet**
| Item | Type | Req | Source |
|---|---|---|---|
| Open meter cabinet (1 slot) | Image | ✔ | 📷 |
| Meter cabinet replacement | Radio | ✔ | 📷: Yes / No / Not sure |
| Meter cabinet number | Freetext | ✔ | 📷 OCR |
| Consultant's signature (locks) | Signature | ✔ | 🧑 |

### Block 2: Heat pump (blue)

**HP: Basic planning information**
| Item | Type | Req | Source |
|---|---|---|---|
| How is hot water supplied? | Checkbox | (parts optional) | 📷 + 💬: Hot water storage tank, Instantaneous water heater |
| Solar thermal system? | Radio | ✔ | 📷 + 💬 |
| Solar thermal, outside view (1 slot) | Image | ✔ | 📷, or **not applicable** if there is none |
| More information about the hot water | Freetext | ✔ | 💬📷 |
| Signature, User (locks) | Signature | ✔ | 🧑 |

**HP: Indoor technical feasibility**
| Item | Type | Req | Source |
|---|---|---|---|
| Current heating system + its nameplate (2 slots) | Image | ✔ ✔ | 📷 |
| Narrowest/lowest passage to the boiler room (dimensions) | Freetext | ✔ | 💬 (consultant measures) |
| Indoor unit location (1 slot) | Image | ✔ | 📷 |
| Wall penetration, inside (1 slot) | Image | ✔ | 📷 |
| Anything else noticeable | Freetext | | 💬📷 |
| Signature, **Customer** (does not lock) + Signature, User (locks) | Signature ×2 | ✔ | 🧑 |

**HP: Outdoor technical feasibility**
| Item | Type | Req | Source |
|---|---|---|---|
| Outdoor unit location with surroundings (1 slot) | Image | ✔ | 📷 |
| Wall penetration, outside (1 slot) | Image | ✔ | 📷 |
| Distance to neighbouring buildings | Radio | ✔ | 📷 + 💬: Detached (> 50 m), 20-50, 10-20, 5-10, < 5 m |
| More information about the outdoor area | Freetext | | 💬📷 |
| Consultant's signature (locks) | Signature | ✔ | 🧑 |

### Block 3: Step 1 - Grid operator registration (purple), segment "PV system"
All 20 items are **optional**. There's no signature.
- **General customer data:** date of birth (Freetext, 💬), § 14a EnWG option Module 1/2 (Radio, 🧑 planner), control box connection EEBUS/Relay (Radio, 🧑), existing PV incl. balcony solar (Radio, 💬📷), existing system details: kWp, inverter, year (Freetext, 💬📷).
- **Meter information:** meter number (Freetext, 📷 OCR), meter location (Freetext, 💬📷), both meter numbers if merged (Freetext), property type (Radio, 7 options: single-family, multi-family, semi-detached, apartment, barn, garage, carport), meters need merging? (Radio), meter change needed? (Radio).
- **Planning documentation:** Description (photo instructions), photo of meter 1.8.0 reading (consumption), photo of meter 2.8.0 reading (feed-in, "if present"), photo of the **closed** service connection box with PV sticker visible, power of attorney (photo or PDF), **Photo quality check** Checkbox (no reflections / correct brightness / no fingers or shadows / multiple angles).
- Image slots here accept `Both` (images and PDFs), not just images.

### Block 4: Step 1 - Grid operator registration (orange), segment "Heat pump"
A shorter version of block 3 with 13 items, all optional: DOB, § 14a, control box, meter number, meter location, **Apply for a meter?**, meter 1.8.0 photo, power of attorney, photo quality check.

---

## 4. Things that will trip up a naive pipeline

1. **Duplicate names.** Blocks 3 and 4 have the **same name** ("Step 1 - Grid operator registration"), and many items repeat (DOB, § 14a, control box, meter number, meter location, meter 1.8.0 photo, power of attorney, photo quality check). → Key everything by `id`. Extract a fact **once** (e.g. `meter_number`) and fan it out to every item that asks for it, so the duplicates can't disagree.
2. **Asbestos has no field.** Tile type options are Beaver tail, Flat tile, Pantile, Frankfurt pan tile, Other. A corrugated fibre cement roof can only be **"Other"**, so the asbestos warning **must** come out as a flag (and a note in "More information about the building"). The same goes for the **main fuse rating**, **roof obstacles** (chimney, skylight, dormer, dish), an **existing wallbox** and **missing free meter space**: the checklist has no field for them, so they belong in flags or freetext.
3. **Option wording differs from CONTEXT.md.** The JSON says "Pantile" (CONTEXT: "hollow pan tile"), "Hot water storage tank", "Detached (> 50 m)", "As soon as possible". → Always pick options by **part id** from the actual JSON, and never hard-code labels.
4. **Required but possibly not applicable.** The solar thermal photo is required even when the answer is "No". The 2.8.0 meter photo applies only if a feed-in meter exists. → Use the `not_applicable` status with a reason, instead of `missing`.
5. **Checkbox: empty is ambiguous.** No hot-water part is required, so "nothing ticked" could mean "unknown" or "neither". → Give the item an explicit status (`missing` versus `filled` with an empty value).
6. **Image slots are about sorting, not just matching.** The two roof slots ask which faces will be covered, the heating item splits the system from its nameplate, and wall penetration splits inside from outside. One photo can belong in several slots (e.g. the meter cabinet photo also shows the meter). Respect `maxAttachments` (10 everywhere here) and `allowedAttachmentType`.
7. **The service connection box photo is of the closed box** with the PV sticker visible. The domain tip about the main fuse being behind the cover means the rating often **isn't** readable. Flag it as "needs human" rather than guessing.
8. **Sensitive fields.** Date of birth and the power of attorney ("including IBAN, BIC, bank and account holder"). → Don't extract bank data with the LLM. Leave the power of attorney for a human to attach, and keep DOB out of logs. This is also a good point for the pitch on Aikido and GDPR.
9. **Planner-only decisions.** § 14a EnWG module and control box connection are rarely settled during a visit. → Default to `needs_human`, unless the transcript explicitly covers them.
10. **Signatures and locks.** There are 7 signatures, 6 of which lock their segment. The copilot fills everything **before** signing. After a lock, corrections shouldn't be possible (or should need re-signing).
11. **Markdown and HTML in descriptions.** Descriptions contain `**...**` and `<mark>...</mark>`. Strip them before using descriptions as prompt context, and render them in the UI.
12. **Freetext "Meter cabinet number" is required** and only comes from a readable photo. It's a good test of OCR and of the photo quality check.

---

## 5. What the pipeline should look like as a result

1. **Parse** the checklist into a flat list of *fillable targets*: `{blockIdx, segmentIdx, itemId, partId?, type, title, description, options, required}`. Skip Title, Description, Signature and the 4 display-only types, but keep Description text as context.
2. **Classify photos** into the image slots (by part id), with a quality check per photo (blur, reflection, fingers). The quality results feed the "Photo quality check" checkbox.
3. **Extract facts** from photos (tile type, meter cabinet age and number, heating type, tank present, distances) and from the transcript (wishes, timeline, ownership, listed status, DOB, measurements), with evidence for each fact (file, or segment index plus quote).
4. **Map facts to items**, using a canonical fact key, so one fact can fill duplicate items, then choose `partId`s from the real options.
5. **Cross-check** photo facts against transcript facts and produce `conflict` items. Per the domain tips, a photo usually wins but it's still flagged.
6. **Rules and flags:** asbestos (fibre cement or "Other" roof), old meter cabinet (wooden board, screw fuses), no hot water tank combined with a heat pump, narrow passage, outdoor unit < 5 m from neighbours, unreadable main fuse, missing required photos.
7. **Evaluate conditions and completion:** visibility pass, then per-segment status (all required tasks filled or N/A → ready to sign).
8. **User corrections:** edit a value or add a photo, then re-run steps 4–7 for affected items only.

### Suggested output per item (extends CONTEXT.md §6)
```json
{
  "itemId": "d9a11fbf-48f0-41ce-a06a-4ff3ad12a64b",
  "type": "Radio",
  "value": { "partIds": ["ffd2bb0f-a95b-4646-9773-2b72075e369d"], "label": "Other" },
  "status": "filled | missing | conflict | needs_human | not_applicable",
  "confidence": 0.85,
  "evidence": [{ "type": "photo", "file": "roof_corrugated_fibre_cement.jpg" }],
  "note": "Corrugated fibre cement sheets, see asbestos flag."
}
```
Image items carry `value: { "<partId>": ["file1.jpg", ...] }`, with a status for each slot.

---

## 6. Test-case checklist (cases worth generating)

- Asbestos roof → tile "Other" + high flag.
- Old meter cabinet with screw fuses → replacement "Yes" + flag. A new cabinet → "No".
- Transcript says "instantaneous heater", photo shows a tank → hot-water `conflict`.
- No solar thermal → Radio "No", photo slot `not_applicable`.
- No house connection box photo → slot `missing` + request to the homeowner.
- Blurry meter photo → meter number `needs_human`, and the quality checkbox stays unticked.
- Homeowner is a tenant → Ownership "Not the owner" + flag (owner's consent needed).
- Outdoor unit spot about 3 m from the neighbour → "< 5 m" + noise flag.
- Meter number read in one block must match the duplicate in the other block.
