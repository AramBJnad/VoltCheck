# 06_bad_photos_electricaloffer

## Enter in the New visit form
- **Checklist type:** `electricalOffer`
- **Checklist template:** untick the example and upload `checklist.json`
- **Transcript:** `transcript.json`
- **Photos:** everything in `photos/` (unchanged copies from `official_testing_material/Hackathon Images`)
- Visit reference, date, engineer: anything

## Expected result

- Quality flags on `fyapcn` (out of focus, finger, glare), `dojgfx` (blurry, glare), `z587n9` (too dark), `hsizg1` (glare).
- Photo quality check: 'No distracting reflections', 'Correct brightness', 'No fingers...' **not** ticked (decided from the photo checks).
- Main fuse rating: **not answerable** (box closed, 1:15) → missing or needs you; flag 'main fuse rating not readable'.
- Meter type = **Digital** (0:52 + `dojgfx`).
- Flag **high**: outdated meter cabinet (`hsizg1`: wooden board, screw fuses).
- Homeowner/consultant requests: retake the meter display and the house front.

## Photos

- `fyapcn`: `Gemini_Generated_Image_fyapcnfyapcnfyap.jpeg`
- `dojgfx`: `Gemini_Generated_Image_dojgfxdojgfxdojg.jpeg`
- `z587n9`: `Gemini_Generated_Image_z587n9z587n9z587.jpeg`
- `hsizg1`: `Gemini_Generated_Image_hsizg1hsizg1hsiz.jpeg`
