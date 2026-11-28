# Sample tests

Test visits for the app. Each folder holds a checklist template, a meeting transcript and photos, plus `CASE.md` with what to enter and what the app should produce.

- **Photos** are unchanged copies from `official_testing_material/Hackathon Images`. None are generated.
- **Transcripts** are written for these tests in the official format (`{meetingName, segments: [{timeSeconds, speaker, text}]}`, like `transcript-1.json`).
- **Checklists** are the official example (`checklist.example.en.json`, copied unchanged) or new templates that use only the types, fields and values of `checklist.types.ts`. `build_cases.py` validates each one against the app's mirror of that file.

Rebuild with `.venv\Scripts\python sample_tests\build_cases.py`.

| Case | Checklist type | Photos | Transcript segments | What it tests |
|---|---|---|---|---|
| [01_pv_heatpump_asbestos_old_cabinet](01_pv_heatpump_asbestos_old_cabinet/CASE.md) | `h360Offer` | 7 | 31 | PV + heat pump on the example checklist: asbestos garage roof, old meter cabinet, two meters to merge |
| [02_photo_contradicts_conversation](02_photo_contradicts_conversation/CASE.md) | `h360Offer` | 4 | 14 | Photos contradict the homeowner: solar thermal and tile type become conflicts; < 5 m flag |
| [03_heat_pump_only_pv_declined](03_heat_pump_only_pv_declined/CASE.md) | `h360Offer` | 6 | 18 | Heat pump only, PV declined: PV items not applicable; 'Not sure' cabinet; readable main fuse |
| [04_conditional_commercial_b360offer](04_conditional_commercial_b360offer/CASE.md) | `b360Offer` | 4 | 11 | New b360Offer template with show/hide conditions on an item and a whole block |
| [05_installation_handover_h360installation](05_installation_handover_h360installation/CASE.md) | `h360Installation` | 4 | 7 | New h360Installation template with display-only items, required checkbox parts and two signatures |
| [06_bad_photos_electricaloffer](06_bad_photos_electricaloffer/CASE.md) | `electricalOffer` | 4 | 7 | New electricalOffer template with bad photos: quality checks, unreadable main fuse |
| [07_invalid_template_rejected](07_invalid_template_rejected/CASE.md) | `electricalRequest` | 2 | 3 | Invalid template (forward condition, CircuitPlan outside h360Installation): must be rejected |
