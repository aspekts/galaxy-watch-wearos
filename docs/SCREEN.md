# Worn (burnt-in) screens

The SM-R800's screen is an OLED: every pixel makes its own light and fades with use, blue
first. On a watch that showed the same face for years, white turns yellow-green inside a
circle, with ghosts of hands, icons and texts. Android and Tizen look the same: it is the
screen, not the software. Only a new screen brings the light back.

What software can do is dim the healthy pixels until they match the worn ones, for each
colour. The picture gets even and loses brightness. Turning the brightness up to make up
for that wears the blue faster.

## How it works here

- `src/hal/hwcomposer_r800.c` (the display composer) multiplies every finished frame by a
  map with a gain for each pixel and colour: `src/hal/screenfix.h`. Any failure shows the
  frame as it is. After two composer starts in one boot that did not last, the correction
  stays off until the next boot. No gain goes below 15 %, so no map can black out the screen.
- **Screen Test** (`tools/screentest/`) writes the map and has the switch: open it and tap.
  No map, no app: no correction. Turn it off after a screen repair.
- Screenshots do not show the correction. With v1.0's composer the app only shows a preview.
- It works only without DECON overlays, which are off by default (`android/OVERLAY`).

## Measuring

1. Screen Test, swipe left: red. Photograph it from straight above, screen as wide as the
   photo, exposure locked and low: no glow, no white. Tap: green, blue. Same again.
2. `python tools/screentest/measure.py red.jpg green.jpg [blue.jpg] -o tools/screentest/assets/gains`
   lines the photos up, takes off what the glass reflects, refuses overexposed ones and writes the map.
3. `tools/screentest/build.sh` packs the map into the app; install that. Without a map the
   app uses a round patch with its own settings (last page).

Leave the blue photo out when blue is as good as gone in the middle. On the first watch
measured it was: roughly 1 % of its light, estimated from photos that differ in exposure.
White cannot come back then. The rim gives up its blue too, red and green are evened out,
and "All green" (last page of the app) sets how warm the one remaining tone looks.

The outermost ring counts as unworn and gives the white. If it is worn too, the result is
even but not neutral. Maps belong to one watch and are not in git.

## Evidence

The composer's code runs in `tests/hal/run.sh` on an ARM emulator with a made-up screen:
output equals the preview, failures end in the plain picture. `tests/test_measure.py`
evens out a made-up worn screen from 10 % spread to 1 %. **On a watch: the app runs and
shows the preview. The new composer has not run on one**, so its speed and its effect on
the battery are not known. Every frame costs one more copy; a still picture costs nothing.

Build: `build/build_hwc.sh`, then `build/mkcandidate.py --composer`.
