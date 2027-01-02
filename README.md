# G8 Lab

Rumble that works in every Android game on the **GameSir G8+ MFi** (the USB-C phone controller), through a small
patch to the controller's own firmware and an Android app that flashes it in about a minute.

Unofficial. Not affiliated with GameSir. Made by one owner who wanted rumble that works.

<p>
  <img src="docs/screenshots/measure.png" width="49%" alt="Measure screen: the controller rumbles, the phone's accelerometer traces it">
  <img src="docs/screenshots/modes.png" width="49%" alt="Mode screen: Android, DualSense and Xbox 360 with their key combos">
</p>

## Why rumble does not work out of the box

The G8+ MFi has two rumble motors, but Android games never get to use them:

| Mode (stock LED) | What Android sees | Rumble in games |
|---|---|---|
| Android (blue) | a gamepad with no rumble output at all | none |
| Xbox 360 (green) | an Xbox 360 pad, handled by the kernel's `xpad` driver | depends on the phone's kernel; on most phones none |
| DualSense (white) | a DualSense, handled by `hid-playstation`, rumble included | broken: every request turns into a ~0.1 s weak tick |

DualSense mode is the one that can work: Android already drives its rumble. The stock firmware just cuts every
rumble command to 100 ms and multiplies the strength by 15, so the motor barely starts before it stops.

## What G8 Lab changes

Firmware **9516** is the official 9011 firmware with a small patch:

- **DualSense rumble that follows the game.** Motor strength 1:1 (0–255), and the rumble lasts until the game stops
  it, so short taps, long rumbles and everything in between come through.
- **Mode switching on M + Home.** Hold M, then Home: the controller buzzes and stops sending buttons to the phone.
  Tap a letter to switch. The stock combos that switched modes by accident are gone. DualSense and Xbox 360 stay
  selected after the controller sleeps or is replugged (stock forgets Xbox 360, and leaves DualSense for Android mode
  when the phone sets the light bar).
- **Rumble tuning from the app.** Overall strength (25 / 50 / 75 / 100 %) and each motor's start threshold and
  maximum, stored in the controller and used in every mode.

| Keys | Mode | LED | Rumble in games |
|---|---|---|---|
| M + Home + **A** | automatic: Android, or iPhone mode on an iPhone | blue / turquoise | no (Android mode has no rumble output) |
| M + Home + **B** | DualSense | white | **yes, in every game** |
| M + Home + **X** | Xbox 360 | green | almost certainly not, unless your phone's kernel `xpad` drives it |

So: flash once, press **M + Home + B**, play.

On an iPhone all three modes switch the same way, and **A** brings the iPhone mode back without a replug. Flashing needs
an Android phone once; the firmware stays in the controller. Rumble in iOS games has not been tested.

## Install

1. Download the APK from [Releases](../../releases) and install it (Android 12 or newer).
2. Connect the controller in **Android mode** (blue LED, the factory default) and open G8 Lab.
3. G8 Lab sees that the controller runs other firmware and offers to flash it. Tap **Flash** and allow USB access
   twice (first for the controller, then for its firmware loader). It takes about a minute.
4. Press **M + Home + B** for DualSense mode. Rumble now works in games.

<p>
  <img src="docs/screenshots/flash.png" width="49%" alt="Full-screen prompt to flash the controller">
  <img src="docs/screenshots/firmware.png" width="49%" alt="Firmware screen">
</p>

### How flashing works, and what could go wrong

- The app downloads the **official** 9011 firmware from GameSir's own update server (`ota.xiaoji.com`), checks its
  SHA-256, and applies the patch from this repository ([`patches/edits_9516.txt`](patches/edits_9516.txt)) on the
  phone. GameSir's firmware is not part of this repository or of the APK.
- It switches the controller into its USB loader the same way GameSir's app does, then writes only the blocks that
  differ. Block 0 is erased first and written last, every block is checked by CRC, then the controller restarts.
- Before erasing anything it compares the controller's blocks with the new image. If fewer than half match (other
  firmware, or not a G8+ MFi) it stops, restarts the controller untouched, and asks.
- If flashing is interrupted, the controller stays in its loader and looks dead to games. Open G8 Lab again and it
  offers to finish the job; GameSir's app can also restore the official firmware from there.
- Prefer GameSir's app? The Firmware screen can save the patched zip to Downloads/GameSir for its "local file"
  update.

Flashing custom firmware is at your own risk. It was developed and tested on one G8+ MFi (wired, USB-C).

## Measured

The app measures rumble with the phone's accelerometer, the controller lying on a bed. In DualSense mode, through
Android's normal rumble path (the same one games use):

| | Stock firmware | G8 Lab |
|---|---|---|
| A 50 ms … 3 s rumble lasts | ~0.1–0.2 s, always | as asked, + ~0.4 s motor spin-down |
| Strength 8 / 64 / 128 / 255 (level, both motors) | a weak tick whatever the value | 0.65 / 1.05 / 1.51 / 2.22 |
| Delay from the request | — | 0–20 ms |

Very short pulses (50–100 ms) stay weak: the motors need ~0.2 s to spin up. At the lowest settings the motors
still run at about a quarter of their top level, which is where they reliably start.

**Strength.** 100 % is the strongest; 75 % (the firmware's default) saves some of the phone's battery, which powers
the motors. At 100 % the small motor stops getting stronger above half strength; setting its maximum to ~150 in
Tuning spreads it over the whole range.

## The app

- **Measure**: rumbles the controller and measures delay, duration and level, plus strength and duration sweeps.
- **Mode**: shows which mode the controller is in and the key combos.
- **Tuning**: strength and per-motor threshold / maximum (Android mode, firmware 9516).
- **Firmware**: download, flash, or save a zip for GameSir's app.

Works with touch or with the controller itself: D-pad to move, A to press, B to stop or go back, LB / RB to switch
screens. Russian and English, following the phone's language.

<p>
  <img src="docs/screenshots/tuning.png" width="49%" alt="Tuning screen">
</p>

## Building

The app builds without Gradle (JDK 17+, Android SDK build-tools 37 and platform 36; `ANDROID_HOME`, or `~/Library/Android/sdk`):

```sh
sh app/build.sh                 # -> app/g8lab.apk, signed with a local debug key
```

Every push to `main` runs the tests and builds the APK on GitHub ([build.yml](.github/workflows/build.yml)); a new
`versionName` in `app/AndroidManifest.xml` also becomes a pre-release.

Firmware tools (Python 3, no extra packages):

```sh
sh tools/fetch_deps.sh          # pi32v2-isa, jun182's mfifw.py, official firmware 8900 + 9011 (gitignored folders)
python3 -I tools/mk9516.py      # assemble the patch -> patches/edits_9516.txt
python3 -I tools/build_fw.py 9011 9516 patches/edits_9516.txt   # -> build/9516/G8-Plus-MFi-firmware-9516.zip
python3 tools/test_modes.py     # runs the patched firmware in an emulator: mode after sleep / replug, M + Home + letter
sh app/test/check.sh            # the app's on-phone build == build_fw.py; the flasher against a simulated loader
```

Layout:

- `app/`: the Android app. A WebView UI (`assets/web`) over a small Java bridge: rumble and accelerometer trials,
  the GameSir vendor channel, the on-phone firmware build and the USB flasher.
- `patches/`: edit files (`<hex offset>:<hex bytes>`) applied to an official image. `edits_9516.txt` is current.
- `tools/`: the patch assembler, zip builder, firmware emulator with its test, and reverse-engineering helpers.
- `docs/NOTES.md`: reverse-engineering notes (firmware layout, USB modes, rumble path, the loader protocol,
  measurements). `docs/DESIGN.md`: the app's design plan.

## Credits

- [jun182/controller-mod-tool](https://github.com/jun182/controller-mod-tool): the G8+ MFi firmware format.
- [jvitkauskas/pi32v2-isa](https://github.com/jvitkauskas/pi32v2-isa): assembler and disassembler for the
  controller's CPU.
- GameSir for the controller and its firmware, which this project only patches.

## License

MIT for the code in this repository (see [LICENSE](LICENSE)). The controller firmware belongs to GameSir and is not
included: the app downloads it from GameSir's server.
