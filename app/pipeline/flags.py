"""S7: flags for the planner. Code rules over the risk cues from photos (S2) and transcripts (S3),
plus gaps the pipeline found. Domain rules from CONTEXT.md section 8."""
from __future__ import annotations

RULES = [
    # (flag id, level, text, cues)
    ("asbestos", "high", "Possible asbestos: corrugated fibre cement roof. Check before any roof work.",
     {"corrugated_fibre_cement"}),
    ("meter_cabinet", "high", "Meter cabinet likely needs replacement (outdated cabinet, screw fuses, wooden board or no free meter space).",
     {"screw_fuses", "wooden_board", "no_free_meter_space", "old_meter_cabinet"}),
    ("neighbour_distance", "high", "Heat pump outdoor unit is less than 5 m from a neighbouring building: check noise rules.",
     {"outdoor_unit_close_to_neighbour"}),
    ("main_fuse", "medium", "Main fuse rating not readable (box closed or label not legible). Needed for heat pump and wallbox sizing.",
     {"main_fuse_not_visible"}),
    ("no_tank", "medium", "No hot water tank seen: a heat pump usually needs a new tank.", {"no_hot_water_tank"}),
    ("access", "medium", "Access to the installation room is narrow or low: check that the indoor unit and tank fit.",
     {"narrow_access"}),
    ("existing_systems", "medium", "Existing systems on site (PV, solar thermal or wallbox) change the plan.",
     {"existing_pv", "existing_solar_thermal", "existing_wallbox"}),
    ("wrong_house", "medium", "Photos may show the wrong building: check the roof photos.", {"wrong_house_suspected"}),
    ("roof_obstacles", "low", "Roof obstacles (chimney, skylight, dormer, satellite dish) reduce usable area and cause shading.",
     {"chimney", "skylight", "dormer", "satellite_dish"}),
    ("water", "low", "Signs of water damage or groundwater history: raise equipment off the floor.", {"water_damage", "groundwater"}),
]


def build(photo_uploads: list[dict], triage: dict, analyses: list[dict], items: dict, compiled, gaps: list[dict],
          assignment: dict) -> list[dict]:
    hits: dict[str, list[tuple[str, dict]]] = {}
    for u in photo_uploads:
        for cue in (triage.get(u["id"]) or {}).get("riskCues", []):
            hits.setdefault(cue, []).append((cue, {"type": "photo", "photoId": u["id"], "file": u["filename"],
                                                   "observation": (triage.get(u["id"]) or {}).get("caption", "")}))
    for a in analyses:
        for r in a["risks"]:
            hits.setdefault(r["cue"], []).append((r["cue"], r["evidence"]))

    flags = []
    for fid, level, text, cues in RULES:
        evs, seen = [], set()
        for c in sorted(cues):  # one photo or quote can carry several cues of the same rule: show it once
            for _, ev in hits.get(c, []):
                key = (ev.get("type"), ev.get("photoId") or ev.get("sourceId"), ev.get("segment"))
                if key not in seen:
                    seen.add(key)
                    evs.append(ev)
        if evs:
            found = sorted({c for c in cues if hits.get(c)})
            flags.append({"id": fid, "level": level, "text": text, "cues": found, "itemIds": [], "evidence": evs[:8]})

    # gaps found by the pipeline itself
    slot_names = {s["id"]: (s["item_id"], f"{s['item_title']} > {s['title']}") for s in compiled.slots}
    for g in gaps:
        item_id, name = slot_names.get(g["slotPartId"], ("", g["slotPartId"]))
        flags.append({"id": f"announced_{g['slotPartId']}", "level": "medium",
                      "text": f"Photo announced during the visit but not uploaded: {name}.",
                      "cues": [], "itemIds": [item_id] if item_id else [], "evidence": [g["evidence"]]})
    used = {u for uids in assignment.values() for u in uids}
    for u in photo_uploads:
        t = triage.get(u["id"]) or {}
        q = t.get("quality") or {}
        bad = [k for k in ("blurry", "reflection", "tooDark", "obstruction") if q.get(k)]
        enh = t.get("enhanced") or {}
        if q.get("blurry"):
            how = ("an AI-enhanced copy (check numbers against the original)" if enh.get("ai") else
                   "a sharpened copy" if enh else "the blurry original (enhancement failed or is off)")
            flags.append({"id": f"blurry_{u['id']}", "level": "medium" if u["id"] in used else "low",
                          "text": f"Blurry photo '{u['filename']}': read from {how}. Retake it if the details matter.",
                          "cues": ["blurry"], "itemIds": [], "evidence": [{"type": "photo", "photoId": u["id"],
                                                                         "file": u["filename"], "observation": q.get("notes", "")}]})
            bad = [b for b in bad if b != "blurry"]
        if bad and u["id"] in used:
            flags.append({"id": f"quality_{u['id']}", "level": "low",
                          "text": f"Photo '{u['filename']}' has quality issues ({', '.join(bad)}). Consider retaking it.",
                          "cues": bad, "itemIds": [], "evidence": [{"type": "photo", "photoId": u["id"], "file": u["filename"],
                                                                     "observation": q.get("notes", "")}]})
        if t.get("error"):
            flags.append({"id": f"photo_error_{u['id']}", "level": "low",
                          "text": f"Photo '{u['filename']}' could not be analysed: {t['error'][:160]}",
                          "cues": [], "itemIds": [], "evidence": []})
    order = {"high": 0, "medium": 1, "low": 2}
    return sorted(flags, key=lambda f: order[f["level"]])
