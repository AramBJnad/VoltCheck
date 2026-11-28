# 04_conditional_commercial_b360offer

## Enter in the New visit form
- **Checklist type:** `b360Offer`
- **Checklist template:** untick the example and upload `checklist.json`
- **Transcript:** `transcript.json`
- **Photos:** everything in `photos/` (unchanged copies from `official_testing_material/Hackathon Images`)
- Visit reference, date, engineer: anything

## Expected result

- Template uses conditions (`checklist.types.ts` lines 59-76): it must validate.
- Existing wallbox = **Yes** → 'Existing wallbox' image item **shown** and filled with `lqvh9l`.
- Solar thermal = **No** → 'Solar thermal collectors' item **hidden** (not counted, not filled).
- Battery = **No** → the whole 'Battery storage' block **hidden**.
- Roof covering = **Flat roof with gravel ballast** (`89lk0k` + 1:30); roof overview ← `89lk0k`.
- Meter cabinet ← `qej4l7`, service connection box ← `g9h527`; replacement = **No** (2:30).
- Flag: existing systems (wallbox).

## Photos

- `89lk0k`: `Gemini_Generated_Image_89lk0k89lk0k89lk.jpeg`
- `lqvh9l`: `Gemini_Generated_Image_lqvh9llqvh9llqvh.jpeg`
- `qej4l7`: `Gemini_Generated_Image_qej4l7qej4l7qej4.jpeg`
- `g9h527`: `Gemini_Generated_Image_g9h527g9h527g9h5.jpeg`
