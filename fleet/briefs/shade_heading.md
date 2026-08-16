# Brief: shade heading

## Goal
shade_heading

## Spec
Given the sun's azimuth in degrees (0 = north, clockwise), return the
heading a person should walk to put the sun at their back — the shade
heading. Always the opposite direction on the compass.

## Tests
shade_heading(0) == 180
shade_heading(90) == 270
shade_heading(180) == 0
shade_heading(359) == 179
