# 05_installation_handover_h360installation

## Enter in the New visit form
- **Checklist type:** `h360Installation`
- **Checklist template:** untick the example and upload `checklist.json`
- **Transcript:** `transcript.json`
- **Photos:** everything in `photos/` (unchanged copies from `official_testing_material/Hackathon Images`)
- Visit reference, date, engineer: anything

## Expected result

- Template contains PlannedLayout, ComponentList, Datasheets, CircuitPlan: valid **only** because the type is `h360Installation` (`checklist.types.ts` lines 8-9). They are display-only: nothing to fill.
- Checkbox 'Installation completed': **New meter cabinet installed** and **Wallbox installed and tested** ticked; 'Outdoor unit mounted' and 'Wall penetration sealed' **not** ticked (1:00, 1:11) → required parts open, segment not ready to sign.
- Slots: new meter cabinet ← `sevd9x`; wallbox ← `lqvh9l`. `qodve7` shows stakes, not a mounted unit; `djus69` shows a marked, unsealed hole: they should not count as the finished state (conflict or needs you).
- Deviations: outdoor unit and core hole not finished yet; follow-up tomorrow.
- Signatures stay empty (never filled by the app).

## Photos

- `sevd9x`: `Gemini_Generated_Image_sevd9xsevd9xsevd.jpeg`
- `qodve7`: `Gemini_Generated_Image_qodve7qodve7qodv.jpeg`
- `djus69`: `Gemini_Generated_Image_djus69djus69djus.jpeg`
- `lqvh9l`: `Gemini_Generated_Image_lqvh9llqvh9llqvh.jpeg`
