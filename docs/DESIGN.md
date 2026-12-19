# G8 Lab: design plan

Subject: a bench tool for one controller, the GameSir G8+ MFi, used on the phone that sits in the controller
(landscape, ~832 x 384 dp on the SM-S948B). Audience: the owner and other G8+ MFi owners who want rumble that works.
Primary job: get rumble right — install the patched firmware, switch the pad to the right mode, see what the motors
actually do, tune them.

## Tokens
Color (the only saturated colors are the pad's own mode LEDs and the vibration trace):
- `--shell` #20262E: controller-shell graphite, the base
- `--panel` #29303A: raised surfaces
- `--rule` #3A4350: lines, grid
- `--ink` #E8EBEF / `--dim` #98A2AE: text
- `--trace` #FFB23E: measured vibration (the hero)
- `--ask` #6E7D90: the requested pulse, drawn behind the trace
- mode LEDs, as the pad lights them: Android blue #5AA2FF, DualSense white #EEF4FF (shown as a glow), X360 green
  #45CF8A; warning #FF6B5E

Type:
- Tektur (variable, wdth + wght; Cyrillic): titles, mode names, every number (tabular figures). Narrow width (wdth 80)
  for dense values, normal width for titles. Its chamfered corners echo the controller's moulding.
- Golos Text: body, hints, buttons.
- Scale on a 1.25 ratio from 14 px: 14 / 17.5 / 22 / 27 / 34.

Layout: a left rail and one working area.
```
┌──────────────┬──────────────────────────────────────────────┐
│ ● DualSense  │                                              │
│ G8+ MFi 9513 │          working area (one screen)           │
│              │                                              │
│ Mode         │   Measure: trace chart takes the full width, │
│ Measure      │   controls in one row under it               │
│ Tuning       │                                              │
│ Firmware     │                                              │
└──────────────┴──────────────────────────────────────────────┘
```
- Rail (176 dp): the pad's LED dot glowing in the current mode color, the mode name, firmware version; then the four
  screens. Left aligned everywhere.
- Working area: one screen at a time, no cards-in-cards; panels only where something is grouped for a reason.

## Principles
1. Color is information: the accent everywhere (focus ring, active tab, LED) is the LED color of the mode the pad is in.
   Nothing else is colored except the trace.
2. The trace is the hero: every measurement shows the requested pulse (grey block) and what the motors did (amber line)
   on the same time axis. One look answers "does it work".
3. Everything works with the pad: D-pad moves focus, A presses, B goes back, LB/RB switch screens. Focus ring is thick
   and in the mode color.
4. Plain Russian verbs on buttons; numbers with units; errors say what to do next.

## Review against defaults
- Dark base with one acid accent (a common default): changed to a mid graphite, not near-black, with semantic accents
  (mode LEDs) instead of one brand accent; the accent changes with the pad's mode.
- Monospace for data labels (a common default): replaced by Tektur narrow with tabular figures.
- No all-caps eyebrows, no numbered markers (the screens are not a sequence; firmware steps are, and only those are
  numbered).
