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

## When blue is nearly gone

On the first watch measured, red and green in the middle are at 90 % and more of the rim's
(in the picture's scale), blue at about 12 %: roughly 1 % of its light. The photos allow
0.5 to 5 %. Bright white cannot come back. The composer then does this (`screenfix.h`):

- Blue is raised to full power as far as needed, so dark and middle tones come out close to
  right; the rim is held to what the middle can show, so that no circle is left.
- Where blue is not enough, the white part of a colour turns warm instead of yellow-green.
  Pure reds, greens and yellows stay.
- Blue things get some red and green, so that they stay visible.

The app's last page sets it: brightness, warm white, blue left, show blue.

## Measuring

1. Screen Test, swipe left: red, then tap for green, blue, grey. Photograph from straight
   above, with the room light on, exposure locked and low: the colour looks dull, nothing
   glows. For blue, expose for the middle instead; the rim may glow.
2. `python tools/screentest/measure.py --red r.jpg --green g.jpg --grey w.jpg --blue b.jpg
   --dots "x,y x,y x,y x,y" -o tools/screentest/assets/gains` lines the photos up, takes off
   reflections and the camera's stripes, refuses overexposed ones and writes the map.
3. `tools/screentest/build.sh` packs the map into the app; install that. Without a map the
   app uses a round patch.

The outermost ring counts as unworn. Maps belong to one watch and are not in git.

## Evidence

The composer's code runs in `tests/hal/run.sh` on an ARM emulator with a made-up screen:
output equals the preview, failures end in the plain picture. `tests/test_measure.py`
evens out a made-up worn screen. On the real one, a photo left out of the map shows the
same ghosts (correlation 0.47, strength 1.25 times the map's), so they fade but do not vanish. **On a watch: the app runs and
shows the preview. The new composer has not run on one**, so its speed and its effect on
the battery are not known. Every frame costs one more copy; a still picture costs nothing.

Build: `build/build_hwc.sh`, then `build/mkcandidate.py --composer`.
