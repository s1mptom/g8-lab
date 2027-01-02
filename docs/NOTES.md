# GameSir G8+ MFi: what we know

Wired USB-C telescopic pad, JieLi BR23/AC635x (pi32v2 CPU) + a second small MCU (`pd.bin`, added in 9011).

## Firmware format
- Official images: `https://ota.xiaoji.com/download/G8-Plus-MFi-firmware-<ver>.zip` (8900: `ota.bin`; 9011: `ota.bin` + `pd.bin`).
- `ota.bin`: plain header, loader table, then the program area at file offset 0x5000, SFC-encrypted
  (key 0x3496, 32-byte blocks, LFSR poly 0x1021, seed `key ^ (offset >> 2)`), CRC16-XMODEM per entry
  (decoded by jun182/controller-mod-tool `mfifw.py`). Runtime address = area offset + 0x1E00000.
- Installed with the GameSir phone app, "local file", in Android mode; the version number in the zip name must be above
  the installed one.

## USB modes (mode byte, 8900 `b[r11+5]`)
| mode | identity | notes |
|---|---|---|
| 1, 4 | 054c:0ce6 DualSense | real 273-byte DS5 descriptor; Linux `hid-playstation` binds, FF_RUMBLE works |
| 6 | 3537:1135/1125 or 045e:028e | X360-style; OUT handler takes `00 08 00 L R` (20 s hold) |
| 7 | 3537:0112 Android | gamepad HID has no output report: no system rumble; vendor HID iface 1 (GCM) |
| 11 | 3537:0112 (USB 1.1) | |
| 13 | 3537:0107 iPhone | iAP2 accessory; only auto-detect (mode 17) leads here |
| 15 | 3537:2106 | ? |
| 17 | 045e:028e X360 | OUT handler ignores rumble (mode not in the switch) |

## Mode switching in 9516 (tools/mk9516.py; 9513 had B Xbox, key bit 4 DualSense, bit 3 mode 13)
- Hold M, then Home: the pad buzzes (150 ms) and sends no buttons to the host; tap A auto-detect (17), B DualSense (4),
  X Xbox 360 (6); Y does nothing. Keys stay muted until all but
  LT / RT are released. Same mode = nothing.
- A up to 9515 was Android (7), so an iPhone got its mode 13 back only after a replug. Now A starts mode 17: the
  detection result (0x1E1EA82) 9 -> 13 iPhone, 4 -> DualSense (PS5), all others -> b[cfg+368] if it is 4, 6, 7, 11 or 13,
  else 7 or 6. So A also sets b[cfg+368] = 7. One switch per press: b[r13+660] holds the mode picked last, because
  detection ends in another mode while A may still be down.
- 9513 / 9514 compared the keys held with M + Home exactly. LT / RT bits are set whenever a trigger is off its zero, so
  with such a trigger the pad buzzed, the letter did nothing and every button stayed muted until LT / RT read 0 or a replug.
  9515 tests the letter's bit and ignores LT / RT.
- Hook: key scanner 0x1E1A488 (`r6 = r0 | r2` builds the key word that feeds both the host report state at
  r13+1472 and the combo words [r13+228..244]) -> call SEL; SEL lives in the stock combo area 0x1E1AB66..0x1E1AC4E,
  which is skipped (all stock mode combos removed). b[r13+660] (old Start + Options latch) = "select active".
- Key word bits: A 0, B 1, physical X 3, physical Y 4 (checked on the pad 2026-12-19: M + Home + X on 9513 gave
  bit 3's mode 13; the older "X -> BTN_WEST" report was wrong), LB 6, RB 7,
  LT 8, RT 9, View 10, Menu 11, Home 12, L3 13, R3 14, Up 16, Down 17, Left 18, Right 19, M 21.
  Scan every 10 ms; [244]/[240]/[236] = held >= 1/2/3 s.
- Other stock M combos stay: M + Up/Down rumble level (0/25/50/75/100 %, default 75 %), M + Start lights,
  M + LT/RT trigger mode, M + A toggle.

## Rumble tuning in 9513 (GCM vendor command 0x25, Android mode only)
- Write: `25 01 40 01 s0 min0 k0 max0 s1 min1 k1 max1`, checksum of bytes 0..62 in [63]. s = strength 0/25/50/75/100
  (/25 = level), k = trigger-rumble flag. 9513 stores min/max in the saved config (cfg+124/125, +128/129);
  max = 0 keeps the saved pair (GameSir's app sends zeros). Config defaults: min 0, max 255, level 3 (75 %).
- motor_set(idx, s, ms): s = 0 -> off; else x = scale% * s / 100, value = x <= 0 ? min : x >= 255 ? max :
  min + x * (max - min) / 255. So min is a start threshold for any non-zero request.
- The read reply leaves min/max fields at 0: the app remembers what it set.

## Flashing over USB without GameSir's app (app/src/lab/rumble/Flasher.java)
Read from GameSir's app 7.0.0 (com.xiaoji.egggame): Kotlin config "JieliUsbPdDeviceConfig(normal 3537:0112,
dfu 3537:2001)", native libJieLiUsbOta.so (class JL_Bootloader, symbols not stripped).
- Enter: in Android mode write 2 bytes `03 01` to the vendor HID interface's OUT endpoint (the GCM channel,
  ep 0x03). The pad re-enumerates as the JieLi loader 3537:2001 within 15 s (GameSir polls every 500 ms).
- Loader: first HID interface with interrupt IN + OUT, 64-byte reports, write timeout 500 ms, read 3000 ms.
- Frame: `AA 55 len16 cmd 00 payload crc16` with len = payload + 2; bytes from cmd on (len bytes) XOR
  `4E 61 BC 00` (index & 3); CRC16-XMODEM over bytes 0..len+4 after the XOR, little endian. Reply: same frame,
  bytes 4..63 XORed; r[4] = cmd, r[5] = status (0 ok), data from r[6].
- C0 init: payload char[16] "app_dir_head" + u8 0 (17 bytes); reply u32 file offset ("upgrade_addr"),
  u32 zone length, u32 flash address ("upgrade_eoffset"), u32 block size ("flash_alignsize"). Retried 5x / 200 ms.
- C4 CRC list: u32 addr, u32 count*block, u32 block (<= 16 blocks); reply u16 CRC16-XMODEM per block.
- C2 erase: u32 addr, u32 mode (1 = 256 B, 2 = 4 KB, 3 = 64 KB). C3 write: u32 addr, u32 len, <= 41 data bytes.
  CA reboot: no payload, no reply.
- Update (startUpgrading): data = ota.bin[offset:] padded with FF to whole blocks; same CRCs everywhere -> reboot;
  else erase block 0, then erase + write each differing block 1..n-1, write block 0 last, check all CRCs, reboot.
- Our extra guard: fewer than half of the blocks match before any erase -> reboot the pad and ask (other
  firmware family or another device). Desktop check against a simulated loader: app/test/FlasherCheck.java.
- Firmware version in GameSir's app: GCM "basic info" reply, for G8+ MFi hex(b[11]) + hex(b[12]).
  G8 Lab instead reads bcdDevice of the Android-mode descriptor (UsbDevice.getVersion(), no permission needed);
  9513 sets it to 0x9513 (stock 0x0100).
- Modes: the firmware has no DS4 descriptor (no 054c:05c4 / 09cc); USB ids are 4c4a:4155 (JieLi default),
  045e:028e (x2), 3537:0112 (x3), 3537:0107, 054c:0ce6, 3537:1135, 3537:1125, 3537:2106.

## Mode switching (stock, same in 8900 and 9011)
- Start + Options (hold): Android -> mode 6 (X360).
- Home + X + Y: -> DualSense (mode 4), **only within ~5 s after a USB (re)connection**
  (timestamp set when the "host connected" flag goes up). Practical way: Start + Options, then Home + X + Y right away.
- M + Home: -> mode 17.
- After a restart only DualSense persists: when the saved settings arrive (0x1E1D19C) or the PD chip reports its USB
  switch (0x1E18DFE), saved mode b[cfg+365] == 4 is kept, anything else becomes 17 (auto-detect; Android on a phone)
  and is saved as 17. 9515 also keeps 6 (Xbox 360).
- Sleep = restart: after 600 s idle (0x1E212A0) the pad saves its settings to the PD chip (0x1E1DDB0) and the main chip
  powers off (0x1E23350); Home / A / B / X / Y wake it and it boots from scratch. The PD chip keeps running and gives the
  settings back ~0.5 s later, as after plugging in.
- DualSense mode can also end by itself: its output report handler (0x1E2206E) calls usbd_mode_switch(7), which saves
  Android, on a report 0x02 with valid_flag1 == 4 (light bar only) and green or blue != 0. Linux hid-playstation sets
  the light bar to (0, 0, 128) on connect and the player LEDs a moment later, from one deferred worker: flags merged
  (0x14) = nothing happens, worker ran in between (4) = the pad leaves for Android, also right after M + Home + B.
  So it depends on the phone's timing (seen on the pad with 9514 on 2026-12-31: woke up in Android, M + Home + B went
  white and back to blue, the second try held). 9515 ignores it when the saved mode is 4; an auto-detected DualSense still yields.
- Checked by running the firmware's own code: tools/test_modes.py on tools/emu.py (main chip only, other chips modelled).
- LED color by mode (table at 0x1E21390, RGB in [0x5940+600]; three full RGB LEDs, any color works): Android 0000FF,
  DualSense FFFFFF, X360 00FF00 (all seen on the pad), mode 11 00FFFF, iPhone FFFFFE once the phone accepted the pad, off
  before that. 9516 makes the iPhone color 00FFFF (turquoise, seen on the pad).

## Rumble
- `motor_set(idx, strength 0-255, duration ms)`: 8900 0x1E18CD2, 9011 0x1E18C4A; per motor scale/min/max config,
  duration counted in 20 ms ticks.
- DS5 output report 0x02 handler (8900 0x1E22142, 9011 0x1E220C8): stock multiplies motor bytes by 15 (max from 17/255)
  and holds only 100 ms; Linux sends one report per start/stop, so every one-shot rumble was a ~0.1 s weak tick.
- GCM vendor command `04 L dL R dR`: duration byte x 250 ms.

## Builds (this project)
| version | base | rumble block | status |
|---|---|---|---|
| 9500 | 8900 | 1..255 -> 104..255, 20 s hold | built, not used |
| 9511 | 9011 | 1..255 -> 104..255, 20 s hold | tested: works, strength range compressed |
| 9512 | 9011 | 1:1, 20 s hold | tested: best; every amplitude spins the motor |
| 9513 | 9011 | = 9512 + M + Home mode select + tunable min/max + bcdDevice 0x9513 marker | flashed from G8 Lab, works |
| 9514 | 9011 | = 9513 with A Android / B DualSense / X Xbox, no mode 13, marker 0x9514 | flashed from G8 Lab, A / B / X checked on the pad; released in v1.0 |
| 9515 | 9011 | = 9514 + a light bar report does not end DualSense + Xbox 360 kept after sleep / replug + letters work with a trigger off its zero, marker 0x9515 | passes tools/test_modes.py; flashed from G8 Lab, modes switch on the pad; the reporter of issue #1 confirmed the sleep fix; released in v1.1 |
| 9516 | 9011 | = 9515 + A detects the phone (Android / iPhone), iPhone LED turquoise, marker 0x9516 | passes tools/test_modes.py; flashed from G8 Lab: A finds an iPhone and an Android phone, on the iPhone B / X and back to A work without a replug; rumble on iOS not checked; released in v1.2 |

## Measurements (Rumble Lab, phone accelerometer ~488 Hz, pad on a mattress)
- Stock DS mode: any one-shot rumble = ~0.1-0.2 s tick; strength graded only for amp 7..17.
- 9512: duration follows the request (+~0.5 s spin-down); steady level (both motors, 1.5 s) 8 -> 0.56, 64 -> 1.06,
  128 -> 1.53, 255 -> 2.23. Motor 1 (weak) saturates near 160. No useful hysteresis after a 255 kick.
- A 50 ms request barely spins the motor (physics).
- 9513 (2026-12-19, flashed from G8 Lab), DS mode through Android's vibrator API: same as 9512 within ~2 %
  (both motors 8 -> 0.65, 64 -> 1.05, 128 -> 1.51, 255 -> 2.22); latency 0-20 ms; felt duration = request + ~0.4 s
  (50 ms -> 0.2 s weak, 400 ms -> 0.9 s, 3000 ms -> 3.5 s). Android mode GCM motor test gives the same curves.
- Floor: with min = 0 a request of 2..4 still runs the motor at ~25 % of its top level (m0 22 Hz of 39 Hz), so the
  start threshold is below motor_set (driver side); raising min is never needed.
- Motor speed (Meter "freq", DFT peak of the accelerometer, < 240 Hz so no folding): m0 22 -> 39 Hz over 4..255,
  m1 38 -> 61 Hz, but m1 gains only 55 -> 61 Hz and +8 % level above 128: the small motor tops out there.
  max1 = 150 spreads it over the whole range (4 -> 0.28, 64 -> 0.62, 160 -> 1.03, 255 -> 1.28 vs 1.41 at 255):
  good at 100 %. m0 stays 0..255.
- Strength 75 % (user choice, battery) hits harder than x0.75: at the same motor_set value (75 % x 255 vs 100 % x 192)
  m0 1.30 vs 1.39, m1 0.74 vs 0.93, repeatable (level must be applied again downstream). At 75 % with max1 150 m1's
  lower half sits on the floor (64 -> 0.32); with max1 255 it is even again: 32 -> 0.31, 64 -> 0.40, 128 -> 0.66,
  192 -> 0.87, 255 -> 1.03 (55 Hz). Final: level 75, min/max 0/255 on both motors = firmware defaults; m0 top 1.30
  vs 1.75 at 100 %.
