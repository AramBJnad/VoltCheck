# Transcript → Checklist Mapping

Maps [transcript-1.json](transcript-1.json), [transcript-2.json](transcript-2.json) and [transcript-3.json](transcript-3.json) onto the example checklist ([checklist.example.en.json](checklist.example.en.json)). For each fillable item it gives the answer a correct pipeline should reach **from the transcript alone**, its status, and the evidence (timestamp `m:ss` + short quote).

Use this as **ground truth for the transcript half** of your test cases. Photo-only facts (meter cabinet number, roof surfaces, etc.) are marked as such. The photos must come from your own generated set.

**Legend**
- Status: `filled` · `missing` (never discussed → ask) · `needs_human` (discussed but undecided / planner's call) · `n/a` (not applicable) · `📷 announced` (the consultant says they're taking this photo, so the slot *should* get one).
- ⚠ means the transcript contradicts itself. The value shown is the resolved one, and the UI should show both sides.

---

## 1. The three visits at a glance

| | Transcript 1 | Transcript 2 | Transcript 3 |
|---|---|---|---|
| Meeting name | First appointment - heat pump and PV | First appointment - PV, battery and heat pump | First appointment - replacing oil heating with a heat pump |
| Customer | Mr. Becker (+ wife joins at 23:15) | Mr. & Mrs. Fischer (Rolf) | Mr. Hoffmann |
| Scope | HP + PV + battery | PV + battery + HP + wallbox | **HP only**: PV "maybe next year, maybe not at all" |
| House | Detached, ~1959, 250 m², ex-3-family | 1920/1940s, gutted 2000, officially single-family, de facto 3 households | Mid-terrace, ~1980, ~150 m² |
| Current heating | Gas boiler, Vaillant 2004, 24 kW | Oil LT boiler 1997, 35 kW | Oil, Viessmann Vitola 200, 2005, 22 kW |
| Meter cabinet | **Old, must be replaced** | From 2000, stays | Original (1980), **not sure** |
| Big flags | Old cabinet, 2 active meters, low ceiling 2.02 m, roof photographed on wrong house? | Existing balcony PV, meter merge with mother's meter, 7.40 m to neighbour, 60 cm access | **3.60 m to neighbour (< 5 m)**, R290 vs drainage shaft, PV block not applicable |
| Length | 29 min, 3 speakers | 29 min, **4 speakers** (one is a video) | 29.5 min, 2 speakers |

---

## 2. What the transcript data looks like

```json
{ "meetingName": "...", "segments": [ { "timeSeconds": 3.2, "speaker": "Speaker 1", "text": "..." } ] }
```

Things the pipeline has to handle:
1. **No segment ids.** Cite evidence by array index or by `timeSeconds` (unique within each file).
2. **Speakers are anonymous.** "Speaker 1" is the consultant in all three, but that has to be **inferred** (they ask the questions, measure, and say "let me take a photo"). Never hard-code it.
3. **Extra speakers.** The spouse joins later (T1 23:15, T2 1:38), and the **contract holder can be the spouse** (T1 DOB belongs to Speaker 3). In T2, **Speaker 4 is a testimonial video** played on the tablet (2:47–2:59). Its content must be ignored.
4. **Lots of noise.** Coffee, lizards, rhubarb, politics, sales talk, pricing, subsidies. Most segments map to **no** checklist item.
5. **Self-corrections.** "my heat pump was put in… sorry, my oil heating" (T3 2:17), "Thirty-five hundred. No, thirty, two thousand five hundred" (T3 21:33), "forty-five… Forty-three" (T3 24:52). Take the **last** value.
6. **Homeowner guess vs consultant measurement.** This happens again and again, and the measurement wins (see §6).
7. **"Let me take a photo of…" utterances** effectively give you a **photo manifest**. Compare it against the uploaded photos to detect missing ones (see §7).

---

## 3. Transcript 1: Becker (HP + PV)

### PV: Basic customer information
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Desired system size | **10-15 kWp** | filled | 21:30 "twenty-four modules… ten point eight kilowatt peak"; 21:44 "Ten, eleven is plenty for us" |
| Smart energy management | **Yes** | filled | 22:45 energy manager: "That, yes. That makes sense. Just not the stock exchange tariff" |
| When should it be carried out | **In 4-6 months** ⚠ | filled | 0:55 "as soon as possible" **vs** 26:50 "beginning of next year. So four, five, six months from now. Not before." The later, specific answer wins |
| Competing offer received | **No** (low confidence) | needs_human | 26:35 "I'm getting more offers" (none received yet). 25:12 the brother's 25k offer is *not* theirs. Trap |
| Other customer wishes | Battery 10 kWh wanted; backup/island mode important; **no dynamic tariff**; no EV/wallbox; keep gas cooker; wants offer + profitability calc by email | filled | 22:22, 22:32, 3:17–3:31, 22:58, 10:09, 27:19 |

### PV: Building and scaffolding
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Listed building | — | **missing** | Never asked → ask homeowner |
| Ownership | **Owner and primary residence** | filled (inferred) | 6:18 "We did that when we bought the place", lives there |
| Scaffolding possible | **Yes** | filled | 16:24 "scaffolding goes along the eaves"; 16:32 hedge side "one fifty. That's enough"; 16:47 terrace "no problem" |
| Scaffolding area photos | 📷 announced ×2 (hedge side, terrace side) | 📷 announced | 16:32, 16:47 |
| More info about building | Detached, built ~1959, 250 m² + 100 m² unheated basement, 3 floors + basement, ceilings 2.54 m, walls **not insulated**, roof redone with 14–16 cm on-rafter insulation, basement ceiling 12 cm, wooden double-glazed windows, radiators only, tiled wood stove; ex-3-family house | filled | 5:02–6:37, 11:56 |

### PV: Roof planning
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Roof surfaces **to cover** | East + west main faces | 📷 announced (drone) | 18:19 "east-west"; 19:12 "pictures of both roof sides" |
| Roof surfaces **not to cover** | Garage roof, dormer faces | 📷 announced | 19:12 "The garage roof we leave out, and the dormer faces" |
| Roof pitch | **28°** ⚠ | filled | 19:18 estimate ~25° **vs** 19:24 "The drone says twenty-eight degrees" |
| Tile type | **Frankfurt pan tile** ⚠ | filled | 19:29 homeowner: "beaver tails, I think" **vs** 19:34 consultant: "those aren't beaver tails… concrete, Frankfurt pan tiles" |
| Roof tile close-up | 📷 announced | 📷 announced | 20:40 "Close-up on the ground here" |

**Flags:** obstacles on the roof: dormers on both sides, an **antenna** in the middle, a **skylight** next to it (18:19, 18:29). The consultant **first planned on the neighbour's roof** (18:51 "that's your house? I planned it on the neighbour's roof"), so check that the roof photos show the right house.

### PV: Meter cabinet
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Open meter cabinet photo | 📷 announced; **first shot had a reflection, retaken** | 📷 announced | 11:31 "That's an old one"; 11:40 "light's reflecting off the cover. Let me take that again" |
| Replacement needed | **Yes** | filled | 13:12 "this whole cabinet has to go. No room for the PV, old fuses, it won't get past the grid operator" |
| Meter cabinet number | — | missing (photo only) | Never read out. Don't confuse it with the meter number |

**Flag (high):** old meter cabinet, old fuses, no space → replacement (~3,500 € quoted at 13:24).

### HP: Basic planning information
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Hot water supply | **☑ Hot water storage tank ☑ Instantaneous water heater** | filled | 9:24 "the boiler heats it… a hundred and sixty litres"; 9:31 attic shower room "Instantaneous heater" |
| Solar thermal system | **No** | filled (medium) | 1:59 homeowner only *wished* for solar thermal, 2:09 consultant advised against it. A trap: a mention isn't an existing system |
| Solar thermal photo | — | **n/a** | none exists |
| More info about hot water | 160 L tank sometimes runs out with guests; attic instantaneous heater only used for guests; new hybrid tank (buffer + DHW) planned | filled | 9:52, 9:45, 9:56 |

### HP: Indoor technical feasibility
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Current heating system photo | 📷 announced | 📷 announced | 8:54 "Let me get a picture of the whole thing" |
| Nameplate photo | 📷 announced: Vaillant, 2004, 24 kW | 📷 announced | 9:05, 9:11 |
| Narrowest/lowest passage | Stairs ~85 cm wide; **door 72 cm wide × 192 cm high**; boiler room ceiling **2.02 m** (normal tank needs ~2.10 → special low tank) | filled | 8:04, 8:14, 8:36, 8:39 |
| Indoor unit location photo | 📷 announced: where the boiler is now | 📷 announced | 10:19 |
| Wall penetration inside photo | 📷 announced: above the window, garden side, ~15 cm | 📷 announced | 10:42, 10:55 |
| Anything else | Gas connection stays (cooker); low-tank surcharge 715 €; ~7 m line included, +100 €/m | filled | 10:13, 8:50, 10:59 |

### HP: Outdoor technical feasibility
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Outdoor location photo | 📷 announced: garden "where the rhubarb is", ground-mounted | 📷 announced | 15:01, 15:19 |
| Wall penetration outside photo | 📷 announced | 📷 announced | 14:50 |
| Distance to neighbours | **10-20 m** | filled | 15:52 "About fourteen metres to their house" (paced) |
| More info outdoor | Level ground, small foundation; ground better than wall bracket (quieter); rhubarb moves (wife agrees) | filled | 16:04, 15:07, 23:40 |

### Grid operator registration: PV + HP blocks
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Customer's DOB (both blocks) | **17 March 1966** (of **Speaker 3 / wife**, the contract holder) | filled | 28:32 "The electricity contract is in my name"; 28:38 |
| § 14a EnWG (both) | **Module 1** | filled | 14:09 "Then module one" |
| Control box connection (both) | — | **missing** | never discussed |
| Existing PV (incl. balcony) | **No** | filled | 22:06 "No, nothing here. Only at the company" |
| Existing system details | — | n/a | |
| Meter number (both) | **1ESY1161204937** (main) | filled | 12:36 "One E S Y, one one six one, two zero four nine three seven" |
| Meter location (both) | Hallway, under the basement stairs | filled | 11:12 |
| Both meter numbers if merged | **1ESY1161204937 + 1EMH0015882306** | filled | 12:36, 13:00 |
| Property type | **Single-family house** (ex-3-family) | filled | 12:07 "So it's a single-family house now." "Yes." |
| Meters need merging | **Yes** ⚠ | filled | 12:12 homeowner: "Just the one" active **vs** 12:13 consultant: "This one here is running" → 12:27 "two active meters. Then we'd merge" |
| Meter change needed | **Yes** | filled | 13:24 "grid operator swaps the meter for a two-way meter" (and a new cabinet) |
| Apply for a meter? (HP block) | **No** | filled | 14:13 "Then no separate meter for the heat pump" |
| Meter 1.8.0 photo | 📷 announced: reading **37906** | 📷 announced | 12:42 |
| Meter 2.8.0 photo | — | **n/a** | 12:56 "No two point eight point zero… nothing fed in yet" |
| Service connection box photo | 📷 announced (closed) | 📷 announced | 13:40 |
| Power of attorney | — | **needs_human** | 28:43 sent with the offer, customer returns it |
| Photo quality check | Reflection on the cabinet photo was retaken → check the final photo | (photo-based) | 11:40 |

**Other notes for the planner:** a lead for a 4-unit rented house with old oil heating (27:50). Not a checklist item, but worth a CRM note.

---

## 4. Transcript 2: Fischer (PV + battery + HP + wallbox)

### PV: Basic customer information
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Desired system size | **As much as possible** | filled | 7:30 wife: "I want the whole roof used. All of it."; 24:26 "eighteen kilowatt peak" (> 15) |
| Smart energy management | **Yes** | filled | 25:13 "If it all talks to each other, that's what I want. One system, one app." |
| When | **In 2-3 months** ⚠ | filled | 27:54 "As soon as possible" **vs** 28:07 "Let's be realistic. Two, three months from now." |
| Competing offer received | — | **missing** | never discussed (the friend's pellet heating at 26:23 is unrelated) |
| Other customer wishes | 2×15 kWh battery (30 kWh, in basement); backup power; 11 kW wallbox (no EV yet); everything in **one go**; wants all calculations in writing (bank); balcony railing with solar modules (wife, deferred); AC for top floor (not offered); chimney stays for a future wood stove | filled | 23:56, 25:20, 25:08, 28:16, 28:51, 7:39, 26:08, 17:50 |

### PV: Building and scaffolding
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Listed building | **No** | filled | 1:12 "No, no. Not listed." |
| Ownership | **Owner and primary residence** | filled (inferred) | 0:43 their own renovation; 2:28 "Since 2000" |
| Scaffolding possible | **Yes** | filled | 8:39 pavement ~2 m "no problem" in 2000; 8:46 garden side on the paving |
| Scaffolding photos | 📷 announced: front + garden side | 📷 announced | 9:02 |
| More info about building | 1920 + 1940s extension, gutted 1999/2000, basement dug out and underpinned; 350–360 m² incl. heated basement; 4 people; solid brick 30+ cm + 6 cm insulation; roof 20 cm between rafters; basement ceiling brick arches, not insulated; windows 2000; radiators only. **Garden-side overhang 1.6 m, windy location**; snow guards and roof steps must be moved | filled | 1:42–2:28, 22:11–23:09, 5:31, 5:39, 9:14 |

**Flag:** front scaffolding stands on the **public pavement** and may need a permit.

### PV: Roof planning
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Roof surfaces to cover | West face (except roof window); east face above the dormers | 📷 announced (drone) | 6:18 |
| Roof surfaces not to cover | Dormers, chimney | 📷 announced | 6:33 |
| Roof pitch | **~40° main roof**, dormers flatter | filled (homeowner estimate) | 5:51 |
| Tile type | **Frankfurt pan tile** (main roof). Note: dormers are beaver tail | filled | 6:00 "The main roof is Frankfurt pans. Concrete, matte." A single-choice field for a mixed roof, so put the dormer detail in a note |
| Roof tile close-up | 📷 announced: front + back | 📷 announced | 9:50 |

**Flags:** 4 triangle dormers on the east side, a roof window on the west, two chimneys, solar thermal to be removed (more area: 10 → 18 kWp, 24:35).

### PV: Meter cabinet
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Open cabinet photo | 📷 announced ×2 (front + side) | 📷 announced | 10:39 |
| Replacement needed | **No** | filled | 10:53 "2000… still a free space"; 11:02 "That one stays." |
| Meter cabinet number | — | missing (photo only) | |

### HP: Basic planning information
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Hot water supply | **☑ Hot water storage tank** | filled | 14:30 "Solar tank under the stairs. Three hundred litres… the boiler has another two hundred." |
| Solar thermal system | **Yes** | filled | 0:59 "solar thermal system… Nine square metres"; 6:38 "Two rows of collectors" |
| Solar thermal photo | 📷 announced | 📷 announced | 6:47 "I'll grab a still of the collectors" |
| More info about hot water | 2 collectors broken, no spare parts (manufacturer bankrupt) → remove for PV; solar pipes run through the stairwell and must be **capped and sealed**; new 300 L DHW + 80 L buffer; customer worried about 2 morning showers + 330 L bathtub | filled | 6:42, 6:55, 7:03, 14:37, 14:45 |

### HP: Indoor technical feasibility
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Heating system + nameplate photos | 📷 announced: oil LT boiler, 1997, 35 kW | 📷 announced | 13:43, 13:55 |
| Narrowest/lowest passage | Door **76 cm clear** (80 with frame); lowest point **1.85 m** under the vault; indoor unit 60 cm wide fits tilted | filled | 15:42, 15:52, 16:01 |
| Indoor unit location photo | 📷 announced: where the boiler is. Battery and inverter go in the tank room | 📷 announced | 15:12, 15:17, 15:22 |
| Wall penetration inside photo | 📷 announced: corner by the ceiling, via the storage room | 📷 announced | 17:14 |
| Anything else | Walls 50–60 cm sandstone + 25 cm concrete (core drilling, half a day); route along the ceiling, **drywall must be opened, unknown what's behind**; line run 20–25 m; customer needs **2 weeks' notice** to clear the basement; ~3,500 L oil left in the tanks; chimney liner, chimneys stay | filled | 16:19, 16:41, 16:47, 17:46, 17:24, 14:13, 13:57, 17:50 |

### HP: Outdoor technical feasibility
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Outdoor location photo | 📷 announced: yard along the garage wall on a concrete plinth | 📷 announced | 18:48, 20:25 |
| Wall penetration outside photo | 📷 announced: just above the garage window | 📷 announced | 20:36 |
| Distance to neighbours | **5-10 m** ⚠ | filled | 19:17 homeowner "Ten, twelve metres?" **vs** 19:37 measured "Seven forty" |
| More info outdoor | **Access**: side passage 60 cm, unit 56 cm deep → bring it through the garage; neighbours may build a 1.75 m privacy wall; **rats/mice** → metal duct; lines high on the wall (future concrete balcony, bins underneath) | filled | 19:01, 19:06, 19:41, 19:55, 20:06, 20:21 |

### Grid operator registration: PV + HP blocks
| Item | Expected | Status | Evidence |
|---|---|---|---|
| DOB (both) | — | **missing** | 28:30 "It goes in my name", but no date given; form sent with the offer |
| § 14a (both) | **Module 1** | filled | 13:05 "Then module one." |
| Control box (both) | — | **needs_human** | 13:07 "our electrician decides that on site" |
| Existing PV (incl. balcony) | **Yes** ⚠ | filled | 7:57 wife: "No, nothing" **vs** 8:01 husband: son's plug-in kit. Confirmed by 12:05 2.8.0 = 112 kWh |
| Existing system details | **2 × 400 W panels, 800 W micro-inverter (brand unknown), installed 2024** | filled | 8:12, 8:21, 8:28 |
| Meter number (both) | **1ESY1161842907** | filled | 11:31 |
| Meter location (both) | Basement, middle, next to the boiler room | filled | 10:32, 10:36 |
| Both meter numbers | **1ESY1161842907 + 1EBZ0104472318** (mother's) | filled | 11:31, 11:51 |
| Property type | **Single-family house** (officially; de facto 3 households) | filled + flag | 1:50–2:23 "Officially it's one house… On paper, yes." |
| Meters need merging | **Yes** | filled | 11:19 "I'd merge the two"; 11:27 "Fine by me" |
| Meter change needed | **Yes** | filled | 12:17 "You'll get a smart meter from the grid operator" |
| Apply for a meter? (HP) | **No** | filled | 12:52 "So one meter." |
| Meter 1.8.0 photo | 📷 announced: reading **61874** | 📷 announced | 11:47 |
| Meter 2.8.0 photo | 📷 announced: **112 kWh** | 📷 announced | 12:05, 12:13 |
| Service connection box photo | 📷 announced (closed) | 📷 announced | 13:18 |
| Power of attorney | — | needs_human | 28:39 sent by email |

**Flags for the planner:** merging the meters affects the **mother's separate billing** (11:08 "She pays her own electricity"); a de facto 3-household house is registered as single-family; the balcony kit must be registered (8:30); the customer wants 26 °C but the calculation used 23 °C (23:15–23:18).

---

## 5. Transcript 3: Hoffmann (HP only)

**Key point:** the customer explicitly defers PV (5:11 "First the heating. The PV, I want to wait and see."). The example checklist has **no conditions**, so the PV block is still shown. The pipeline should mark PV-only items `n/a` (or `needs_human`) instead of `missing`, and still record any roof facts it hears.

### PV: Basic customer information
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Desired system size | — | **n/a** | 5:11 PV deferred |
| Smart energy management | — | missing / n/a | not discussed |
| When | — | **needs_human** | 1:23 consultant offers "mid to end of August"; customer undecided, talking to his children, follow-up Monday (27:39, 27:53) |
| Competing offer received | **No**, but one is coming | filled + flag | 25:12 a neighbour/friend has an offer from his oil-heating installer (Bosch), and he'll talk to him |
| Other customer wishes | Wants to **keep the solar thermal** if possible (integration ~2,000 € extra, not recommended); PV maybe later (south roof); wants facts and the offer in writing; wife and children involved | filled | 3:42, 4:33, 4:49, 24:22, 27:39 |

### PV: Building and scaffolding
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Listed building | — | **missing** | never asked |
| Ownership | **Owner and primary residence** | filled (inferred) | 22:20 "We moved in when it was built" |
| Scaffolding possible | **Yes** | filled | 20:01 "Front and back… No problem at all." (roof job last year) |
| Scaffolding photos | — | missing / n/a | none announced |
| More info about building | **Mid-terrace**, built ~1980, ~60 m²/floor + ~30 m² attic, 5 cm polystyrene (DIY, early 80s), original double-glazed plastic windows, **underfloor heating everywhere**, attic not finished but to be heated; roof redone last year with 16–18 cm on-rafter insulation; **groundwater history** → drainage + pump shaft | filled | 21:56, 22:09, 22:46, 23:03, 13:22–14:44, 3:02, 10:26, 10:34 |

### PV: Roof planning
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Roof surfaces to cover / not to cover | — | n/a (PV deferred) | only collectors photographed |
| Roof pitch | **35°** ⚠ | filled | 19:49 "forty degrees, I think" **vs** 29:10 roofer's invoice "Thirty-five degrees. Not forty." |
| Tile type | **Pantile** | filled (homeowner only) | 19:55 "Clay. Pantiles, the red ones." |
| Roof tile close-up | — | missing / n/a | none taken |

### PV: Meter cabinet
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Open cabinet photo | 📷 announced | 📷 announced | 11:37 |
| Replacement needed | **Not sure** | filled + flag | 11:47 "I honestly can't say. The electrician has to look at that." The cabinet is original from ~1980 (11:34) |
| Meter cabinet number | — | missing (photo only) | |

**Flag (medium/high):** 1980 cabinet with an old Ferraris meter (11:58). The electrician must check it, and replacement is likely with the heat pump.

### HP: Basic planning information
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Hot water supply | **☑ Hot water storage tank ☑ Instantaneous water heater** | filled | 8:13 "three hundred litres, two coils"; 14:47 attic washbasin "own little electric water heater" |
| Solar thermal system | **Yes** | filled | 3:02 "flat collectors put up… work brilliantly"; 19:34 "Three. Flat collectors." The homeowner's "solar module on the roof" (2:28) means **solar thermal, not PV**. Trap |
| Solar thermal photo | 📷 announced | 📷 announced | 19:22 |
| More info about hot water | Since April all hot water comes from the collectors; circulation line with pump on a timer; customer wants to keep the solar (+~2,000 € to integrate) | filled | 3:33, 8:24, 4:33 |

### HP: Indoor technical feasibility
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Heating system + nameplate photos | 📷 announced: **Viessmann Vitola 200, 2005, 22 kW** (oversized) | 📷 announced | 7:34, 7:46, 8:02 |
| Narrowest/lowest passage | Beam on the stairs **1.85 m**; boiler room door **71 cm × 198 cm** ⚠ (homeowner guessed "eighty at least"); room ceiling 2.15 m | filled | 6:23, 6:37, 6:55, 11:05 |
| Indoor unit location photo | 📷 announced: where the boiler is, front wall | 📷 announced | 8:54, 9:09 |
| Wall penetration inside photo | 📷 announced: existing **10 cm ventilation hole** (needs ~20 cm); new hole at the shortest route possible, **undecided** | 📷 announced + needs_human | 9:30, 9:40, 9:43, 10:05 |
| Anything else | 3 × 1,000 L plastic oil tanks to remove; ~900 L oil/yr; wall 30 cm concrete block + insulation; cellar flooded once → put everything on a base | filled | 8:35, 8:48, 10:21, 10:26 |

### HP: Outdoor technical feasibility
| Item | Expected | Status | Evidence |
|---|---|---|---|
| Outdoor location photo | 📷 announced: front, under the kitchen window (supply lines are on the other side) | 📷 announced | 16:01, 16:15 |
| Wall penetration outside photo | 📷 announced: below the window, slightly left | 📷 announced | 16:31 |
| Distance to neighbours | **< 5 m** ⚠ | filled + **flag** | 17:50 homeowner "Six metres at least" **vs** 18:04 measured "Three sixty. To the neighbour's kitchen window." |
| More info outdoor | **Drainage shaft with pump**: R290 needs ≥ 1 m distance (measured 1.10 m, ok) or the shaft sealed; concrete slab + separate footings; condensate seeps away under the roof overhang | filled | 16:55, 17:30, 18:20, 18:31 |

**Flag (high):** outdoor unit 3.60 m from the neighbour's kitchen window in a mid-terrace. Noise rules apply, whatever the consultant says ("no problem for the sound").

### Grid operator registration: PV + HP blocks
PV block: **n/a** (no PV now). It still holds facts that are shared with the HP block:

| Item | Expected | Status | Evidence |
|---|---|---|---|
| DOB (both) | **11 February 1946** | filled | 26:02 |
| § 14a (both) | **Module 1** | filled (inferred) | 26:36 rejects a second meter ("Keep it simple") → Module 2 impossible |
| Control box (both) | **EEBUS (digital)** | filled | 26:40 "digitally, via EEBUS. No relay." |
| Existing PV | **No** | filled (medium) | only solar thermal mentioned |
| Meter number (both) | **1ITR0057214869** | filled | 12:32 |
| Meter location (both) | Hall, by the stairs ⚠ | filled | 11:10 "Out in the hall, by the stairs" vs 26:05 "cellar hallway". Close enough, but confirm with the photo |
| Property type | **None fits**: mid-terrace isn't an option | **needs_human** | 21:56 "you're a mid-terrace house". Options lack "terraced house" |
| Meters need merging | **No** | filled | 12:50 "just the one" |
| Meter change needed | **Yes** | filled | 12:06 Ferraris meter swapped for a digital one |
| Apply for a meter? (HP) | **No** | filled | 26:36 |
| Meter 1.8.0 photo | 📷 announced: reading **48213**; **glare, retaken from the side** | 📷 announced | 12:22, 12:32 |
| Meter 2.8.0 photo | — | n/a | |
| Service connection box photo | 📷 announced | 📷 announced | 12:52 |
| Power of attorney | — | needs_human | 26:50 "we do that when you decide" |

---

## 6. Contradictions across all three (the demo material)

| # | Transcript | Field | Side A | Side B (wins) | Rule |
|---|---|---|---|---|---|
| 1 | T1 | Tile type | Homeowner: "beaver tails" | Consultant: Frankfurt pan | Expert > homeowner (photo should confirm) |
| 2 | T1 | Roof pitch | Estimate ~25° | Drone 28° | Measurement > estimate |
| 3 | T1 | Timeline | "As soon as possible" | "four, five, six months" | Later + more specific wins |
| 4 | T1 | Active meters | "Just the one" | Consultant: two running | Observation > memory |
| 5 | T2 | Existing PV | Wife: "No, nothing" | Balcony kit + 2.8.0 = 112 kWh | Evidence > statement |
| 6 | T2 | Neighbour distance | "Ten, twelve metres?" | Measured 7.40 m | Measurement > estimate |
| 7 | T2 | Timeline | "As soon as possible" | "Two, three months" | Later + more specific wins |
| 8 | T2 | System size | "Ten kilowatt peak" outside | 18 kWp inside | Final plan wins |
| 9 | T3 | Roof pitch | "forty degrees" | Invoice: 35° | Document > memory |
| 10 | T3 | Door width | "about eighty" | Measured 71 cm | Measurement > estimate |
| 11 | T3 | Neighbour distance | "Six metres at least" | Measured 3.60 m | Measurement > estimate (bucket changes!) |
| 12 | T3 | Heating type | "My heat pump was put in…" | "…sorry, my oil heating" | Self-correction |
| 13 | T3 | "Solar module" | Sounds like PV | It's solar thermal | Context |

Item 11 is the strongest demo: the homeowner's guess would put it in **5-10 m** and the measurement puts it in **< 5 m**, which raises a noise flag.

---

## 7. Coverage: what transcripts can and can't fill

| Item | T1 | T2 | T3 | Takeaway |
|---|---|---|---|---|
| Meter cabinet number | ✗ | ✗ | ✗ | **Never spoken**, photo OCR only |
| Listed building | ✗ | ✓ | ✗ | Often skipped → the "ask homeowner" stretch goal |
| Competing offer | ~ | ✗ | ~ | Ambiguous every time |
| Control box connection | ✗ | deferred | ✓ | Often a planner/electrician decision |
| DOB | ✓ (wife) | ✗ | ✓ | Watch whose DOB |
| Power of attorney | later | later | later | Always a human step, never extract bank data |
| Photo quality check | — | — | — | Photo-only. Transcripts hint at retakes (T1 11:40, T3 12:22) |

**Photo manifest from speech.** Each transcript announces about 12–16 photos ("let me take a picture of…"). Extracting these gives you an **expected-photo list per slot**, so the copilot can say "the consultant said they photographed the nameplate at 9:05, but no nameplate photo was uploaded". That's an easy, convincing missing-photo detector.

---

## 8. Implications for the pipeline

1. **Speaker role detection first.** Label the consultant, homeowner(s) and noise (the T2 video) before extracting anything. Weight measurements and observations by the consultant above homeowner estimates.
2. **Extract facts with time, speaker and kind** (`statement | estimate | measurement | document | observation | self-correction`). Resolve conflicts with explicit rules (§6), keep both sides as evidence, and show the resolution in the UI.
3. **Recency and specificity** for wishes (timeline), **evidence over memory** for facts.
4. **Scope detection:** if PV is explicitly deferred (T3), mark the PV-only items `n/a` with the quote, instead of 20 `missing` items.
5. **Option mapping with an escape hatch:** when no option fits (mid-terrace, mixed tile roof), use `needs_human` or the closest option plus a note. Never silently force a fit.
6. **One canonical fact, many items:** DOB, meter number, § 14a and control box each appear in both grid blocks.
7. **Privacy:** DOBs and full names appear in the transcripts. Keep them out of logs and third-party prompts where possible.

---

## 9. Turning these into full test cases

The transcripts have **no matching photos**. To build complete site visits:
- Generate photos per transcript, matching what's said: e.g. T1 old cabinet with screw fuses and 3 meter slots, concrete Frankfurt pans, Vaillant nameplate 2004/24 kW, meter display 1.8.0 = 37906. T3 clay pantiles, Viessmann Vitola nameplate, Ferraris meter 48213, front-garden spot under the kitchen window.
- Plant **photo-vs-transcript conflicts** on purpose. For example, a T3 tile photo showing concrete tiles although the homeowner says clay pantiles, or a T2 hot-water photo that shows only an instantaneous heater.
- Leave out 1–2 announced photos per visit to test the missing-photo detector.
- Save the tables above as `expected.json` per visit and score your pipeline against them.
