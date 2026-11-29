"""Builds the sample test cases in sample_tests/<case>/.

Every case has:
  checklist.json   a checklist template following checklist.types.ts (the example is copied verbatim where used;
                   new templates use only the types, fields and enums defined in checklist.types.ts)
  transcript.json  a generated meeting transcript in the official format: {meetingName, segments:[{timeSeconds, speaker, text}]}
  photos/          photos copied unchanged from official_testing_material/Hackathon Images (nothing generated)
  CASE.md          what to enter in the form and what the app should produce

Run:  .venv\\Scripts\\python sample_tests\\build_cases.py
"""
from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OFFICIAL = ROOT / "official_testing_material" / "Hackathon Images"
EXAMPLE = json.loads((ROOT / "checklist.example.en.json").read_text(encoding="utf-8"))
COLORS = {"green": "#92d050", "blue": "#425889", "purple": "#7b2465", "orange": "#ff7a00"}  # from the example


def photo(short: str) -> Path:
    hits = [p for p in OFFICIAL.iterdir() if f"_{short}" in p.name]
    if len(hits) != 1:
        raise SystemExit(f"official photo {short}: {len(hits)} matches")
    return hits[0]


# --- checklist builders (fields exactly as in checklist.types.ts) --------------------------------
class Ids:
    def __init__(self, case: str):
        self.case = case

    def __call__(self, *path: str) -> str:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"sample-tests/{self.case}/" + "/".join(path)))


def radio(ids, key, title, options, required=True, description="", dropdown=False, cond=None):
    it = {"id": ids(key), "type": "Radio", "title": title, "description": description, "required": required,
          "isDropdown": dropdown, "parts": [{"id": ids(key, o), "text": o} for o in options]}
    return _cond(it, cond)


def checkbox(ids, key, title, options, description="", cond=None):
    it = {"id": ids(key), "type": "Checkbox", "title": title, "description": description,
          "parts": [{"id": ids(key, t), "text": t, "required": req} for t, req in options]}
    return _cond(it, cond)


def image(ids, key, title, description, slots, cond=None):
    it = {"id": ids(key), "type": "Image", "title": title, "description": description,
          "parts": [{"id": ids(key, s[0]), "title": s[0], "description": s[1], "required": s[2],
                     "maxAttachments": s[3], "allowedAttachmentType": s[4]} for s in slots]}
    return _cond(it, cond)


def freetext(ids, key, title, description="", required=False, rows=3, single=False, cond=None):
    return _cond({"id": ids(key), "type": "Freetext", "title": title, "description": description, "required": required,
                  "rows": rows, "isSingleLine": single}, cond)


def signature(ids, key, title, person="User", locks=True, required=True):
    return {"id": ids(key), "type": "Signature", "required": required, "locksSegment": locks, "title": title,
            "description": "I hereby confirm that the information documented above is correct.", "signingPersonType": person}


def title_item(ids, key, title):
    return {"id": ids(key), "type": "Title", "title": title}


def description_item(ids, key, title, description):
    return {"id": ids(key), "type": "Description", "title": title, "description": description}


def cond(action, item, part_text, filled=True):
    """ConditionalAction on `item` (a Radio/Checkbox dict built above) and its part with `part_text`."""
    pid = next(p["id"] for p in item["parts"] if p["text"] == part_text)
    return {"action": action, "condition": {"type": "partFilled", "filled": filled, "itemId": item["id"], "partId": pid}}


def _cond(it, c):
    if c:
        it["conditionalAction"] = c
    return it


def segment(name, color, items, c=None):
    s = {"name": name, "textColor": "#ffffff", "backgroundColor": COLORS[color], "items": items}
    if c:
        s["conditionalAction"] = c
    return s


def block(name, color, segments, c=None):
    b = {"name": name, "textColor": "#ffffff", "backgroundColor": COLORS[color], "segments": segments}
    if c:
        b["conditionalAction"] = c
    return b


QUALITY_PARTS = [("No distracting reflections", False), ("Correct brightness (adjust the brightness settings)", False),
                 ("No fingers, shadows or other objects in the picture", False),
                 ("Important areas photographed from different angles", False)]


# --- transcripts ---------------------------------------------------------------------------------
def transcript(name: str, lines: list[tuple[float, int, str]]) -> dict:
    times = [t for t, _, _ in lines]
    assert times == sorted(times), f"{name}: times not increasing"
    return {"meetingName": name, "segments": [{"timeSeconds": t, "speaker": f"Speaker {s}", "text": x} for t, s, x in lines]}


# =================================================================================================
# Cases
# =================================================================================================
CASES: list[dict] = []

# --- 01 ------------------------------------------------------------------------------------------
CASES.append({
    "key": "01_pv_heatpump_asbestos_old_cabinet",
    "type": "h360Offer", "checklist": EXAMPLE,
    "photos": ["j2dsl7", "jjtt1y", "x5hset", "lzqddu", "3pcwxa", "qodve7", "r6syot"],
    "transcript": transcript("First appointment - PV and heat pump (Wagner)", [
        (4.0, 1, "Good morning, Mrs. Wagner. I'm here for the solar and the heat pump."),
        (8.5, 2, "Morning. Come in. We want both, PV and a heat pump. And a battery, if it makes sense."),
        (15.2, 1, "Is it your house, and you live here yourselves?"),
        (18.0, 2, "Yes, we bought it in 2003 and we live here. Not listed or anything."),
        (24.6, 1, "And when would you like it done?"),
        (27.1, 2, "As soon as possible, really. The boiler is twenty years old."),
        (33.0, 1, "How big a system are you imagining?"),
        (36.4, 2, "Something like eight kilowatt peak. We don't need the whole roof."),
        (42.9, 1, "Do you want an energy manager, so the heat pump runs on solar power when it can?"),
        (47.3, 2, "Yes, definitely."),
        (51.0, 1, "Have you had another offer already?"),
        (53.8, 2, "No, you're the first."),
        (120.4, 1, "Let's look at the roof. The main roof is concrete Frankfurt pan tiles, I see. Let me get a close-up."),
        (131.2, 2, "And the garage? The roof over there is those grey corrugated sheets, from the seventies."),
        (138.9, 1, "Corrugated fibre cement from the seventies can contain asbestos. We leave that roof out. I'll photograph it."),
        (150.3, 1, "Pitch on the main roof, I'd say thirty-five degrees. Scaffolding fits on both sides, there's a paved path."),
        (240.0, 1, "Where's your meter cabinet?"),
        (243.5, 2, "Basement, by the stairs."),
        (250.1, 1, "Okay. That's an old one: wooden board, screw-in fuses, and two meters. No free space. It has to be replaced."),
        (262.7, 2, "Two meters? Ah, the second one is the old granny flat."),
        (268.4, 1, "Then we merge them into one. Let me photograph the cabinet and the meter display."),
        (330.0, 1, "This is the heating. Gas boiler on the wall, and the hot water comes from that tank next to it?"),
        (336.2, 2, "Yes, about a hundred and fifty litres."),
        (341.9, 1, "Photo of the boiler. The new indoor unit would go here, where the boiler hangs now."),
        (352.0, 1, "The door down here is eighty wide, ceiling two twenty. That's fine for the indoor unit."),
        (420.0, 1, "Outside: I'd put the outdoor unit here on the lawn. I've marked the foundation with four stakes."),
        (431.6, 2, "How far is the neighbour?"),
        (434.0, 1, "Let me measure. Twelve metres to their house. No problem."),
        (445.2, 1, "Last thing: for the grid operator I need the meter number. One E S Y, one one six one, five five three two one zero."),
        (470.8, 1, "And reduced grid fees: module one, the flat discount, keeps it simple."),
        (474.5, 2, "Module one, yes."),
    ]),
    "expect": [
        "Flag **high**: possible asbestos (garage roof `j2dsl7`, corrugated fibre cement; said at 2:18).",
        "Flag **high**: meter cabinet replacement (`jjtt1y`: wooden board, screw fuses, two meters).",
        "Tile type = **Frankfurt pan tile** (transcript + `x5hset`). Meter cabinet replacement = **Yes**.",
        "Hot water = **Hot water storage tank** (photo `lzqddu` + 5:36). Solar thermal = **No** is not said: stays missing or needs you.",
        "Distance = **10-20 m** (measured 12 m). Timeline = **As soon as possible**. Size = **7-10 kWp**. Competing offer = **No**.",
        "Meter number **1ESY1161553210**, meters need merging = **Yes**, § 14a = **Module 1**.",
        "Slots: roof not to cover ← `j2dsl7`; roof tile ← `x5hset`; meter cabinet ← `jjtt1y`; heating ← `lzqddu`; "
        "indoor location ← `3pcwxa`; outdoor location ← `qodve7`; meter 1.8.0 ← `r6syot`.",
        "Missing: nameplate, wall penetrations, service connection box, date of birth (homeowner requests drafted).",
    ],
})

# --- 02 ------------------------------------------------------------------------------------------
CASES.append({
    "key": "02_photo_contradicts_conversation",
    "type": "h360Offer", "checklist": EXAMPLE,
    "photos": ["n1y805", "7y7qae", "vytndz", "pg4729"],
    "transcript": transcript("First appointment - heat pump (Schulz)", [
        (3.1, 1, "Hello Mr. Schulz. Today it's mainly about the heat pump, right?"),
        (6.8, 2, "Yes. Heat pump first. Solar maybe later."),
        (14.0, 1, "What kind of tiles do you have on the roof?"),
        (16.9, 2, "Red clay pantiles. The old kind."),
        (22.5, 1, "And is there anything on the roof already, solar thermal or PV?"),
        (25.8, 2, "No, nothing on the roof."),
        (31.0, 1, "How do you get hot water?"),
        (33.6, 2, "From the tank in the basement. And in the guest bathroom there's a small electric heater under the sink."),
        (95.4, 1, "I've taken a few photos of the roof and the guest bathroom."),
        (180.2, 1, "Outside: the unit would stand here by the front walkway."),
        (184.9, 2, "The neighbours are quite close on this side."),
        (189.0, 1, "Let me measure. Three fifty to their wall."),
        (194.3, 2, "That close?"),
        (197.6, 1, "Three point five metres. I'll note it for the planners, they check the noise."),
    ]),
    "expect": [
        "**Conflict**: solar thermal system. Homeowner says nothing on the roof (0:25) but `n1y805` and `7y7qae` show flat solar thermal collectors.",
        "**Conflict**: tile type. Homeowner says red clay pantiles (0:16); the photos show concrete Frankfurt pan tiles.",
        "Hot water = **Hot water storage tank + Instantaneous water heater** (0:33; `vytndz` shows the under-sink heater): no conflict.",
        "Distance = **< 5 m** (measured 3.50 m) and flag **high**: outdoor unit close to the neighbour.",
        "Solar thermal photo slot ← `n1y805`/`7y7qae`; outdoor location ← `pg4729`; `vytndz` fits no slot (unplaced photo).",
    ],
})

# --- 03 ------------------------------------------------------------------------------------------
CASES.append({
    "key": "03_heat_pump_only_pv_declined",
    "type": "h360Offer", "checklist": EXAMPLE,
    "photos": ["b30evs", "299wuk", "a7y88l", "jqbxgm", "pg4729", "djus69"],
    "transcript": transcript("First appointment - replacing oil heating (Krüger)", [
        (5.0, 1, "Morning, Mrs. Krüger. You want to replace the oil heating with a heat pump?"),
        (9.4, 2, "Exactly. Only the heat pump. No solar, we're not interested in PV."),
        (16.2, 1, "Understood. Is this your house?"),
        (18.7, 2, "Yes, we built it in 1978 and still live here."),
        (60.3, 1, "This is the boiler. Oil, floor-standing. The indoor unit would stand right here."),
        (66.0, 2, "The tanks are in the next room, two thousand litres."),
        (71.4, 1, "The door is seventy-five wide and two metres high. That works."),
        (130.8, 1, "Meter cabinet in the hall. That's the original one from 1978, with the old disc meter."),
        (137.1, 2, "Does it have to go?"),
        (139.5, 1, "Honestly, I can't say. The electrician has to check it. I'll photograph it and the meter."),
        (150.2, 1, "And the house connection box below: three times thirty-five amps. Photo of that too."),
        (210.6, 1, "Outside, the unit goes at the front, next to the walkway. The core hole comes out below the basement window, I've marked it."),
        (222.0, 1, "To the neighbour's window it's four twenty. I measured it."),
        (226.5, 2, "Is that enough?"),
        (228.9, 1, "It's under five metres, so the planners check the noise. We'll find a solution."),
        (290.0, 1, "For the registration: your date of birth?"),
        (292.4, 2, "Third of May, nineteen fifty-two."),
        (296.0, 1, "Grid fee: one meter, module one. The control box connects digitally, EEBUS."),
    ]),
    "expect": [
        "Scope: PV declined (0:09). PV-only items (system size, roof photos, scaffolding photo, tile photo, the PV-only "
        "questions of the 'Step 1 - Grid operator registration / PV system' block) = **not applicable**. Photos needed "
        "whatever is installed (meter 1.8.0, service connection box) stay filled even in PV sections.",
        "Meter cabinet replacement = **Not sure** (2:19) with flag **high** from the photos (`299wuk`/`a7y88l`: disc meter, no free space).",
        "Main fuse is readable (`jqbxgm` '3 x 35 A', 2:30): no 'main fuse not readable' flag.",
        "Distance = **< 5 m** (measured 4.20 m) and flag **high**.",
        "Heat pump grid block: date of birth **3 May 1952**, § 14a **Module 1**, control box **EEBUS (digital)**.",
        "Slots: heating + indoor location ← `b30evs`; meter cabinet ← `299wuk`; meter 1.8.0 ← `a7y88l`; service box ← `jqbxgm`; "
        "outdoor location ← `pg4729`; wall penetration outside ← `djus69`.",
    ],
})

# --- 04: conditional b360Offer template ------------------------------------------------------------
ids4 = Ids("04")
wallbox_q = radio(ids4, "wallbox_q", "Is there an existing wallbox?", ["Yes", "No"])
thermal_q = radio(ids4, "thermal_q", "Is there an existing solar thermal system?", ["Yes", "No"])
battery_q = radio(ids4, "battery_q", "Is a battery storage wanted?", ["Yes", "No"])
CHECKLIST_04 = {
    "name": "Commercial site visit (sample)",
    "type": "b360Offer",
    "blocks": [
        block("Commercial PV", "green", [
            segment("Site and existing systems", "green", [
                title_item(ids4, "t1", "Existing systems"),
                wallbox_q,
                image(ids4, "wallbox_img", "Existing wallbox", "Photograph the existing wallbox and its label.",
                      [("Existing wallbox", "", True, 5, "Image")], cond=cond("show", wallbox_q, "Yes")),
                thermal_q,
                image(ids4, "thermal_img", "Solar thermal collectors", "Photograph the collectors from outside.",
                      [("Solar thermal collectors", "", True, 5, "Image")], cond=cond("hide", thermal_q, "No")),
                battery_q,
                freetext(ids4, "notes", "Notes on the site", "Anything else relevant for planning"),
                signature(ids4, "sig1", "Consultant's signature"),
            ]),
            segment("Roof", "green", [
                radio(ids4, "roof_cover", "Roof covering", ["Concrete pan tiles", "Clay tiles",
                      "Corrugated fibre cement", "Flat roof with gravel ballast", "Other"]),
                image(ids4, "roof_img", "Roof overview", "Overview of the roof areas for PV",
                      [("Roof overview", "Drone or high viewpoint", True, 10, "Image")]),
                freetext(ids4, "roof_notes", "Roof obstacles", "Vents, hatches, parapets, shading", rows=2),
            ]),
            segment("Electrical", "green", [
                image(ids4, "cab_img", "Meter cabinet", "Open meter cabinet",
                      [("Open meter cabinet", "", True, 5, "Image"), ("Service connection box", "", False, 5, "Both")]),
                radio(ids4, "cab_repl", "Meter cabinet replacement", ["Yes", "No", "Not sure"]),
            ]),
        ]),
        block("Battery storage", "blue", [
            segment("Battery planning", "blue", [
                freetext(ids4, "bat_loc", "Planned battery location", required=True, rows=2),
                image(ids4, "bat_img", "Battery location", "", [("Battery location", "", True, 5, "Image")]),
            ]),
        ], c=cond("show", battery_q, "Yes")),
    ],
}
CASES.append({
    "key": "04_conditional_commercial_b360offer",
    "type": "b360Offer", "checklist": CHECKLIST_04,
    "photos": ["89lk0k", "lqvh9l", "qej4l7", "g9h527"],
    "transcript": transcript("Site visit - bakery building (Meier GmbH)", [
        (2.5, 1, "Good morning, Mr. Meier. We're looking at PV for the bakery building."),
        (7.9, 2, "Yes. The flat roof over the production hall is free."),
        (15.0, 1, "Do you already have a wallbox?"),
        (17.2, 2, "Yes, one in the garage for the delivery van."),
        (21.8, 1, "I'll take a picture of it. And any solar thermal on the roof?"),
        (25.0, 2, "No, none."),
        (29.6, 1, "Would you want a battery storage?"),
        (32.1, 2, "No battery. We use the power during the day anyway, the ovens run from four in the morning."),
        (90.4, 1, "The roof: flat, gravel ballast, a parapet all around, a vent pipe and a roof hatch. I've got a photo."),
        (150.7, 1, "Meter cabinet is fairly new, white, digital meter. Does it have to be replaced? No, that one stays."),
        (158.3, 1, "And the house connection box, I'll photograph that as well."),
    ]),
    "expect": [
        "Template uses conditions (`checklist.types.ts` lines 59-76): it must validate.",
        "Existing wallbox = **Yes** → 'Existing wallbox' image item **shown** and filled with `lqvh9l`.",
        "Solar thermal = **No** → 'Solar thermal collectors' item **hidden** (not counted, not filled).",
        "Battery = **No** → the whole 'Battery storage' block **hidden**.",
        "Roof covering = **Flat roof with gravel ballast** (`89lk0k` + 1:30); roof overview ← `89lk0k`.",
        "Meter cabinet ← `qej4l7`, service connection box ← `g9h527`; replacement = **No** (2:30).",
        "Flag: existing systems (wallbox).",
    ],
})

# --- 05: h360Installation with display-only items ------------------------------------------------
ids5 = Ids("05")
done_q = checkbox(ids5, "done", "Installation completed", [
    ("Outdoor unit mounted and connected", True), ("Wall penetration sealed", True),
    ("New meter cabinet installed", True), ("Wallbox installed and tested", False)])
CHECKLIST_05 = {
    "name": "Installation handover (sample)",
    "type": "h360Installation",
    "blocks": [
        block("Installation", "blue", [
            segment("Planned system", "blue", [
                {"id": ids5("layout"), "type": "PlannedLayout", "title": "Planned roof layout",
                 "itemsToShow": ["Roof", "PanelArea", "Chimney", "Window", "HeatPump"]},
                {"id": ids5("components"), "type": "ComponentList", "title": "Planned components",
                 "itemsToShow": ["AirHeatpump", "IndoorUnitAirHeatpump", "WarmwaterStorage", "Wallbox"]},
                {"id": ids5("sheets"), "type": "Datasheets", "title": "Datasheets and warranties",
                 "datasheetItemsToShow": ["AirHeatpump", "Wallbox"], "warrantyItemsToShow": ["AirHeatpump"],
                 "instructionItemsToShow": ["Wallbox"]},
                {"id": ids5("circuit"), "type": "CircuitPlan", "title": "Circuit diagram"},
            ]),
            segment("Installation documentation", "blue", [
                description_item(ids5, "hint", "Document the finished work",
                                 "Take clear photos of every finished component."),
                image(ids5, "cab", "New meter cabinet", "Open, with the new meter installed",
                      [("New meter cabinet, open", "", True, 5, "Image")]),
                image(ids5, "outdoor", "Outdoor unit location", "",
                      [("Outdoor unit on its foundation", "", True, 5, "Image")]),
                image(ids5, "pen", "Wall penetration, outside", "Sealed core hole",
                      [("Sealed wall penetration", "", True, 5, "Image")]),
                image(ids5, "wb", "Wallbox", "", [("Installed wallbox", "", False, 5, "Image")]),
                done_q,
                freetext(ids5, "dev", "Deviations from the plan", "Anything installed differently than planned"),
                signature(ids5, "sig_c", "Customer's signature", person="Customer", locks=False),
                signature(ids5, "sig_u", "Installer's signature", person="User", locks=True),
            ]),
        ]),
    ],
}
CASES.append({
    "key": "05_installation_handover_h360installation",
    "type": "h360Installation", "checklist": CHECKLIST_05,
    "photos": ["sevd9x", "qodve7", "djus69", "lqvh9l"],
    "transcript": transcript("Installation handover - heat pump and wallbox (Becker)", [
        (3.0, 1, "So, Mr. Becker, everything is in. Let me walk you through it."),
        (9.6, 1, "The new meter cabinet is installed, white, with the new digital meter. Photo."),
        (60.2, 1, "Outside: the foundation area is marked, the concrete comes tomorrow, so the outdoor unit isn't mounted yet."),
        (68.8, 2, "So it's not running yet?"),
        (71.0, 1, "Not yet. Tomorrow afternoon. And the core hole is marked here below the window; we drill and seal it tomorrow too."),
        (130.5, 1, "The wallbox in the garage is installed and tested, eleven kilowatt."),
        (137.9, 2, "Good. Then I'll sign tomorrow when everything is done."),
    ]),
    "expect": [
        "Template contains PlannedLayout, ComponentList, Datasheets, CircuitPlan: valid **only** because the type is "
        "`h360Installation` (`checklist.types.ts` lines 8-9). They are display-only: nothing to fill.",
        "Checkbox 'Installation completed': **New meter cabinet installed** and **Wallbox installed and tested** ticked; "
        "'Outdoor unit mounted' and 'Wall penetration sealed' **not** ticked (1:00, 1:11) → required parts open, segment not ready to sign.",
        "Slots: new meter cabinet ← `sevd9x`; wallbox ← `lqvh9l`. `qodve7` shows stakes, not a mounted unit; `djus69` shows a marked, "
        "unsealed hole: they should not count as the finished state (conflict or needs you).",
        "Deviations: outdoor unit and core hole not finished yet; follow-up tomorrow.",
        "Signatures stay empty (never filled by the app).",
    ],
})

# --- 06: electricalOffer, bad photos ---------------------------------------------------------------
ids6 = Ids("06")
CHECKLIST_06 = {
    "name": "Electrical check (sample)",
    "type": "electricalOffer",
    "blocks": [
        block("Electrical installation", "orange", [
            segment("Meter and main fuse", "orange", [
                image(ids6, "cab", "Meter cabinet", "Open meter cabinet, whole cabinet in the picture",
                      [("Open meter cabinet", "", True, 5, "Image")]),
                image(ids6, "meter", "Meter display", "Readable meter number and 1.8.0 reading",
                      [("Meter display", "", True, 5, "Image")]),
                image(ids6, "hak", "Service connection box", "Main fuse rating must be readable",
                      [("Service connection box", "", True, 5, "Image")]),
                image(ids6, "facade", "House from the street", "", [("Front of the house", "", False, 3, "Image")]),
                radio(ids6, "fuse", "Main fuse rating", ["3 x 35 A", "3 x 50 A", "3 x 63 A", "Other"]),
                radio(ids6, "mtype", "Meter type", ["Ferraris (disc)", "Digital", "Smart meter"]),
                checkbox(ids6, "quality", "Photo quality check", QUALITY_PARTS),
                freetext(ids6, "notes", "Notes", rows=2),
            ]),
        ]),
    ],
}
CASES.append({
    "key": "06_bad_photos_electricaloffer",
    "type": "electricalOffer", "checklist": CHECKLIST_06,
    "photos": ["fyapcn", "dojgfx", "z587n9", "hsizg1"],
    "transcript": transcript("Electrical check (Yilmaz)", [
        (4.2, 1, "Mr. Yilmaz, I'll take a few photos of the electrics."),
        (40.0, 1, "Meter cabinet: very old, wooden board, screw fuses. The flash is reflecting, sorry."),
        (52.3, 1, "The meter is a digital one, eBZ. The display is hard to read with the glare."),
        (75.8, 1, "The house connection box is in the dark corner by the ladder. It's closed, I can't see the fuse rating."),
        (84.1, 2, "Should I open it?"),
        (85.9, 1, "No, that's sealed by the grid operator. We'll ask them."),
        (130.0, 1, "And one of the house from the street. Oh, my finger was in it."),
    ]),
    "expect": [
        "Quality flags on `fyapcn` (out of focus, finger, glare), `dojgfx` (blurry, glare), `z587n9` (too dark), `hsizg1` (glare).",
        "Photo quality check: 'No distracting reflections', 'Correct brightness', 'No fingers...' **not** ticked (decided from the photo checks).",
        "Main fuse rating: **not answerable** (box closed, 1:15) → missing or needs you; flag 'main fuse rating not readable'.",
        "Meter type = **Digital** (0:52 + `dojgfx`).",
        "Flag **high**: outdated meter cabinet (`hsizg1`: wooden board, screw fuses).",
        "Homeowner/consultant requests: retake the meter display and the house front.",
    ],
})

# --- 07: invalid template (must be rejected) -------------------------------------------------------
ids7 = Ids("07")
later = radio(ids7, "later", "Is a heat pump planned?", ["Yes", "No"])
early = image(ids7, "early", "Heating room", "", [("Heating room", "", True, 5, "Image")])
early["conditionalAction"] = cond("show", later, "Yes")   # points FORWARD to a later item: not allowed (types.ts:55)
CHECKLIST_07 = {
    "type": "electricalRequest",
    "blocks": [
        block("Request", "purple", [
            segment("Request data", "purple", [
                early, later,
                {"id": ids7("circuit"), "type": "CircuitPlan", "title": "Circuit diagram"},  # only h360Installation (types.ts:8-9)
                freetext(ids7, "notes", "Notes"),
            ]),
        ]),
    ],
}
CASES.append({
    "key": "07_invalid_template_rejected",
    "type": "electricalRequest", "checklist": CHECKLIST_07,
    "photos": ["rmd9u5", "dick59"],
    "transcript": transcript("Phone request - electrical check (Novak)", [
        (2.0, 1, "Hello, this is about the electrical check you requested."),
        (6.4, 2, "Yes, we might want a heat pump later and want to know if the electrics are okay."),
        (14.9, 1, "Can you send photos of your meter cabinet? Then we'll plan the visit."),
    ]),
    "expect": [
        "The visit is **rejected** with error messages, nothing is run:",
        "- item 'Heating room' has a condition that refers to an item that does not come earlier (`checklist.types.ts` line 55);",
        "- a CircuitPlan item only occurs in h360Installation checklists (lines 8-9), this one is electricalRequest.",
    ],
})


# =================================================================================================
def validate(cl: dict) -> list[str]:
    """Check against the app's mirror of checklist.types.ts (app/checklist/model.py)."""
    import sys
    sys.path.insert(0, str(ROOT))
    from app.checklist.model import parse_checklist
    return parse_checklist(cl)[1]


def main() -> None:
    index = []
    for case in CASES:
        folder = HERE / case["key"]
        if folder.exists():
            shutil.rmtree(folder)
        (folder / "photos").mkdir(parents=True)
        (folder / "checklist.json").write_text(json.dumps(case["checklist"], indent=2, ensure_ascii=False), encoding="utf-8")
        (folder / "transcript.json").write_text(json.dumps(case["transcript"], indent=2, ensure_ascii=False), encoding="utf-8")
        for short in case["photos"]:
            shutil.copy(photo(short), folder / "photos" / photo(short).name)
        errors = validate(case["checklist"])
        should_fail = case["key"].startswith("07")
        assert bool(errors) == should_fail, f"{case['key']}: validation {'passed' if not errors else errors}"
        md = [f"# {case['key']}", "",
              "## Enter in the New visit form",
              f"- **Checklist type:** `{case['type']}`",
              "- **Checklist template:** " + ("tick *Use the example template*" if case["checklist"] is EXAMPLE
                                               else "untick the example and upload `checklist.json`"),
              "- **Transcript:** `transcript.json`",
              "- **Photos:** everything in `photos/` (unchanged copies from `official_testing_material/Hackathon Images`)",
              "- Visit reference, date, engineer: anything", "",
              "## Expected result", ""] + [f"- {e}" for e in case["expect"]] + [
              "", "## Photos", ""] + [f"- `{s}`: `{photo(s).name}`" for s in case["photos"]]
        (folder / "CASE.md").write_text("\n".join(md) + "\n", encoding="utf-8")
        index.append((case["key"], case["type"], len(case["photos"]), len(case["transcript"]["segments"])))
        print(f"{case['key']}: {case['type']}, {len(case['photos'])} photos, "
              f"{len(case['transcript']['segments'])} segments, template {'rejected as intended' if errors else 'valid'}")
    readme = ["# Sample tests", "",
              "Test visits for the app. Each folder holds a checklist template, a meeting transcript and photos, plus "
              "`CASE.md` with what to enter and what the app should produce.", "",
              "- **Photos** are unchanged copies from `official_testing_material/Hackathon Images`. None are generated.",
              "- **Transcripts** are written for these tests in the official format "
              "(`{meetingName, segments: [{timeSeconds, speaker, text}]}`, like `transcript-1.json`).",
              "- **Checklists** are the official example (`checklist.example.en.json`, copied unchanged) or new templates "
              "that use only the types, fields and values of `checklist.types.ts`. `build_cases.py` validates each one "
              "against the app's mirror of that file.", "",
              "Rebuild with `.venv\\Scripts\\python sample_tests\\build_cases.py`.", "",
              "| Case | Checklist type | Photos | Transcript segments | What it tests |", "|---|---|---|---|---|"]
    what = {
        "01": "PV + heat pump on the example checklist: asbestos garage roof, old meter cabinet, two meters to merge",
        "02": "Photos contradict the homeowner: solar thermal and tile type become conflicts; < 5 m flag",
        "03": "Heat pump only, PV declined: PV items not applicable; 'Not sure' cabinet; readable main fuse",
        "04": "New b360Offer template with show/hide conditions on an item and a whole block",
        "05": "New h360Installation template with display-only items, required checkbox parts and two signatures",
        "06": "New electricalOffer template with bad photos: quality checks, unreadable main fuse",
        "07": "Invalid template (forward condition, CircuitPlan outside h360Installation): must be rejected",
    }
    for key, typ, n_photos, n_seg in index:
        readme.append(f"| [{key}]({key}/CASE.md) | `{typ}` | {n_photos} | {n_seg} | {what[key[:2]]} |")
    (HERE / "README.md").write_text("\n".join(readme) + "\n", encoding="utf-8")
    print("wrote sample_tests/README.md")


if __name__ == "__main__":
    main()
