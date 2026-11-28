# 07_invalid_template_rejected

## Enter in the New visit form
- **Checklist type:** `electricalRequest`
- **Checklist template:** untick the example and upload `checklist.json`
- **Transcript:** `transcript.json`
- **Photos:** everything in `photos/` (unchanged copies from `official_testing_material/Hackathon Images`)
- Visit reference, date, engineer: anything

## Expected result

- The visit is **rejected** with error messages, nothing is run:
- - item 'Heating room' has a condition that refers to an item that does not come earlier (`checklist.types.ts` line 55);
- - a CircuitPlan item only occurs in h360Installation checklists (lines 8-9), this one is electricalRequest.

## Photos

- `rmd9u5`: `Gemini_Generated_Image_rmd9u5rmd9u5rmd9.jpeg`
- `dick59`: `Gemini_Generated_Image_dick59dick59dick.jpeg`
