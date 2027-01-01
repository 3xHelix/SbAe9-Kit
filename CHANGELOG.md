# Changelog

SbAe9-Kit: the shared base of SbAe9-SBC and SbAe9-AudioMon.

## 0.10.0 (2027-01-01)

Pairs with driver 0.15.3. The fake card's default changes, so apps may need to
update tests that relied on greyed-out controls.

- Driver 0.15.3 never greys the effects, EQ, SBX or speaker controls (alsactl
  restore skipped greyed controls, so effects saved in Direct Mode were lost
  at each reboot). `FakeMixer(greys=False)` is the new default: every control
  stays active, the snapshot's flags too, and no INFO events. `greys=True`
  gives the drivers before 0.15.3. New `FakeMixer.heard()`: which stages are
  in the path by the driver's rule (EQ: Direct Mode off and SBX on or Scout
  Mode off), for apps that now work it out themselves.
- `sbx_lock`: on 0.15.3 the AE-9 keeps an SBX write in Direct Mode (nothing
  is sent until Direct Mode goes off); the AE-7 and AE-5 keep the lock
  (`FakeAe7Mixer` / `FakeAe5Mixer` pass `sbx_lock=True`). Default: as
  `greys`.
- The AE-5 fake defaults to `driver="0.15.3"`: `ae5_led` defaults to 1, so
  the three LED controls are there unless `led=False`; `card_info()` says
  0.15.3 with `ae5_led` "Y". `driver="0.15.1"` (0.15.2 is the same) and
  "0.15.0" keep the old behaviour (LEDs only with `led=True`, greying on).
- `ae9.dump_dirs()` / `ae9.dump_files(reports=False)`: 0.15.3's
  `ae-full-dump` writes `~/ae-dumps/ae9|ae7|ae5-dump-<stamp>.txt` (and
  `-report-<stamp>.tar.gz`); older dumps stay in `~/ae9-dumps`, which may be a
  link to the new folder. Both are read, `ae-dumps` first, newest first.

## 0.9.3 (2026-12-30)

- The live AE-9 fake is on the released driver 0.15.2 (`testing.DRIVER_VERSION`
  "0.15.2", was "0.14.2"): `ae9_card.json` (version, srcversion, the module
  options 0.15.x added: ae5, ae5_led, ae5_led_global, dac_lock_wait_ms,
  dac_start_win; ae7=1) and `pw_ae9_live.json` (WirePlumber's
  `api.acp.pro-channels`, the Analog Out's headroom) re-snapshotted idle in DSP
  mode on 2026-12-30. The AE-9's controls are unchanged since 0.14.2, so
  `ae9_controls_live.json` stays as it was.

## 0.9.2 (2026-12-30)

- New `sbae9kit.testing.ae7`: a live AE-7 fake from a real Sound Blaster AE-7
  on driver 0.15.1 (snapshot 2026-12-30): `FakeAe7Mixer` (78 controls, idle,
  DSP mode, headphone virtualization stays on as on the AE-5), `pw_objects()`
  (Analog Out, Optical Out, Mic-in, What U Hear) and `card_info()`. New
  fixtures `ae7_controls.json`, `pw_ae7_live.json`, `ae7_card.json`.
- The AE-7 keeps Creative's AE-7 jack name "Card Headphone Headset-out
  Plugged"; 0.15.1's rename to "Card Headphone Plugged" is the AE-5's only.
  The model row (`boards.MODELS["ae7"]`) already matched the card.
- `waiting()` has a new state, "firmware": the AE-7 / AE-5 opt-in is on
  (`etc/modprobe.d/<key>-override.conf` or its udev rule) but Creative's DSP
  firmware (`creative-ae9/ctefx-desktop.bin` and `ctefx-ae9-overlay.bin` in
  `/lib/firmware`, `/lib/firmware/updates` or `/etc/firmware`) isn't there.
  Driver 0.15.2 checks for it first, so the card stays on the kernel's driver
  (or, an ASMedia AE-7, on none), and the apps used to say the support was
  off. `WAITING[key]["firmware"]` words, `firmware_command()` ("sudo
  ae-get-firmware <Creative's AE-9 installer .exe>", by installed name; then
  reboot), `firmware_missing()`, `opted_in()`, and `testing.fake_opt_in()`.
  If both images are only in the old place (`/lib/firmware`, by their AE-9
  sizes; the driver takes them but the hand-over doesn't), `waiting_info()`
  offers the opt-in command instead (`sudo ae-ae7-enable`, which copies them
  into `creative-ae9/`; then reboot): `old_firmware()`, `OLD_FIRMWARE`.
  Apps that pick their own words by state should add "firmware".
- `make_fake_capture(..., reconnect=True)`: after `FakePipeWire.restart()`
  the next `take()` makes the capture node again with a new id, as a real
  pw-record capture that restarts does (`.reconnects` counts them);
  `reconnect=False` keeps the old behaviour (gone for good). A stopped
  capture stays stopped.

## 0.9.1 (2026-12-30)

The fake card behaves more like the real one, and the open PCM's format and
native DSD come from the kit.

- `testing.mixer.FakeMixer`, as the released driver 0.15.1 does (with
  `driver_rules`, the default for the live card and the AE-5):
  - "EQ Preset" sets the pre-gain and the ten bands to its curve
    (`EQ_PRESETS`, shown in whole dB as the driver rounds them, `eq_step()`)
    and sends a VALUE event for every other DSP control, even for the same
    item again.
  - "Scout Mode Switch" on saves Smart Volume (switch, level, mode), the EQ
    Switch and the EQ, then sets Smart Volume on at 90 in mode 0 and the EQ
    on with Scout's curve (`EQ_SCOUT`); off puts them back. Same events.
  - "Headphone Virtualization Switch" stays on where the board can't turn
    it off (`hp_virt_off=False`, the AE-5's default): off snaps back.
- `FakeMixer`, always, as the kernel does: a write to a read-only control
  raises AlsaError(EPERM) and isn't logged in `.writes` (use `external()`
  or `plug()` for what the card itself changes), and a write that changes
  nothing sends no event (it's still logged).
- `FakeMixer.plug(name, plugged=True)`: a jack's plug control changes; on the
  head unit's 3.5 mm headphone jack with "Head Unit Auto Switch" on, "Head
  Unit Output" follows (headphones in, speakers out).
- `ae9.pcm_stream()`, `pcm_format()`, `hw_params_fields()`, `dsd_info()`,
  `DSD_BITS`, `DSD64_HZ`: the open PCM's hw_params fields, its format, and a
  native DSD stream's bit clock and name ("DSD64"). SBC and AudioMon each
  had their own; `testing.fake_hw_params()` opens a PCM in a fake tree.
- `testing.pipewire.FakePipeWire`: the AE-9's nodes keep the snapshot's
  params (EnumFormat, Format, Props ...), as other cards' did; `restart()`
  is a PipeWire restart (every object back with new ids, app streams
  reconnected, captures and hand-made links gone; `.restarts` counts).
- Removed `ae9.AE9_KEYS`: nothing used it.

## 0.9.0 (2026-12-26)

The AE-5 on driver 0.15.1: Line-In, the input choice, the front header and
the opt-in LEDs.

- `testing.ae5`: 79 controls, rc1's 76 plus three from 0.15.1-rc2
  (6e776c1b): "Multipurpose Input Select" (Microphone / Line-In / Front
  Microphone), "Line-In Capture Volume" (0-99, -90 dB in 1 dB steps, mute)
  and the read-only "Front Panel Headphone Plugged". The idle DSP-mode state
  stays rc1's. 0.15.1 renames "Card Headphone Headset-out Plugged" to "Card
  Headphone Plugged". `card_info()` is rc2's (hp_custom cleared) with the
  release's version "0.15.1" and srcversion, and 0.15.1's new module options
  `ae5_led` and `ae5_led_global` (28); `RELEASE_SHA256` names the release
  module (the srcversion doesn't tell 0.15.1 builds apart).
- `led=True` (`controls()`, `FakeAe5Mixer`, `card_info()`): the driver
  loaded with ae5_led=1, with its three CARD controls (`LED_CONTROLS`, in the
  driver's place after "Line Out Virtualization Switch"; start values LEDs 0,
  switch on, brightness 100):
  "AE-5 On-Card LEDs" (bytes, R G B for LEDs 0-4), "LED Switch" and "LED
  Brightness" (0-100).
- `driver="0.15.0"` (`controls()`, `FakeAe5Mixer`, `card_info()`): the AE-5
  as the released 0.15.0 has it (76 controls, the old jack name, 24
  options), for an app's test of a card without 0.15.1's inputs.
- `boards.MODELS["ae5"]`: `line_in`, `input_select` and `front_mic` are
  True; new `lighting_option` "ae5_led" (as the AE-7's `dsd_option`:
  `lighting` stays False, read the option or the controls). Driver 0.15.0
  has none of these controls, so read them, as before.
- The AE-9 fixtures' custom headphone profiles read "Custom 1-3" again and
  `hp_custom` is empty: the snapshot had carried one system's own names.
  A test keeps every fixture that way, and `tools/snapshot_card.py` now
  clears them itself (`hp_custom` and the four custom profile names).
- `AE5_WAITING["kernel"]` reads as a choice, not a fault: "The AE-5 is on
  the kernel's own driver, which runs it well; the driver's experimental
  AE-5 support is off." (the command and reboot flag unchanged).
- `boards.MODELS["ae7"]`: `speaker_codes` "ae9", as the driver's source has
  it; notes brought to 0.15.x.

## 0.8.3 (2026-12-23)

The driver's commands by whichever name is installed, ready for driver
0.15.1, and fixes from a fresh review of 0.7.3 to 0.8.2.

- Driver 0.15.1 renames its commands from ae9-<x> to ae-<x> (ae9-reload to
  ae-reload, ae9-ae7-enable to ae-ae7-enable, ...); the old names stay as
  links until 0.16.0 at the earliest. New in `boards` (and `ae9`):
  - `driver_tool(name)`: the path of ae-<name>, else ae9-<name>, else None.
  - `tool_name(name)`: the name to show users, the installed one (ae9-<name>
    when neither is, which works on every driver to 0.15.x).
  - `enable_command(key)`, `status_command(key)`: the AE-7 / AE-5 opt-in
    lines by the installed name; `waiting_info(key, state)`: WAITING's
    entry with that command.
  - Unchanged: AE7_ENABLE, AE7_STATUS, AE5_ENABLE, AE5_STATUS keep the old
    names, and the reload notice file stays `ae9-reload` (RELOAD_NOTICE).
- `updates.install()` refuses a release that isn't newer than the running
  version, on its own, not only through `available()`.
- `updates.http_get` turns a cut-off answer (`http.client.HTTPException`)
  and a bad URL (`ValueError`) into UpdateError, as it did network errors.
- `Mixer.db_scale()` retries with a 4 KiB buffer when a control's TLV
  doesn't fit 256 bytes (it gave None).
- `tools/snapshot_card.py` saves each integer control's dB scale (`"db"`)
  from the card itself; checked against the AE-9 on 0.14.2, it gives the
  same 20 scales as the 0.8.2 fixture.
- New tests: `test_fixtures.py` (the controls, PipeWire and card files of a
  snapshot agree, and the AE-9's is on `DRIVER_VERSION`) and
  `test_driver_tools.py`.

## 0.8.2 (2026-12-21)

The live AE-9 fake is re-snapshotted on the released driver 0.14.2 (Joe's
AE-9, PipeWire running, card idle). `testing.DRIVER_VERSION` is "0.14.2".

- Same 76 controls, types, ranges and items as 0.14.1; only the card's state
  differs (SBX off with its FX inactive, Speaker Config 1, EQ off at flat,
  Optical Out on). The real card lists the device-0 Playback Channel Map
  first; it reads 0 while idle.
- `ae9_controls_live.json` carries the card's dB scales (from amixer), so
  `FakeMixer().db_scale()` answers as the card does: Master -127 dB in
  0.5 dB steps, Capture -90 dB in 1 dB steps with mute, Mic Gain 0/10/20 dB,
  EQ and Speaker Level -12 dB in 1 dB steps. Controls without a TLV give
  None as before.
- `ae9_card.json`: version 0.14.2, the new `ae7_dsd` parameter (N), and
  spdif_out Y. `pw_ae9_live.json`: the card's PipeWire nodes on 0.14.2.

## 0.8.1 (2026-12-21)

Driver 0.14.2 (tagged 2026-12-20; pairs with SBC v0.30.0 and AudioMon
v0.5.4). From SBAE9's brief.

- `testing.FakeMixer.set()` on an enum with an item past its list raises
  `AlsaError(EINVAL)` and changes nothing, as every enum on driver 0.14.2
  does (and most did before: the fake stored any index). `.writes` still
  logs the try. The ca0132 fake keeps that driver's way: the write is
  ignored, no error.
- `boards.MODELS["ae7"]`: DSD is released opt-in on 0.14.2. `dsd` stays
  False (off by default); the new feature word `dsd_option` names the
  module option, "ae7_dsd": with it on, hw:AE7,0 also offers DSD_U32_BE,
  2 ch, 88.2 kHz, with Direct Mode on only. SBC v0.30.0 has a switch for it.
- Driver Health stays 9 values on 0.14.2 and 0.15.0 (mic-watch isn't in
  either). The live fixtures stay as they are until the AE-9 is snapshotted
  on 0.14.2.

## 0.8.0 (2026-12-20)

The update checker moves into the kit from SBC, so AudioMon can use it too.
Asked for by SBC (planned since SBC 0.27.0).

- `sbae9kit.updates`: SBC's check (GitHub's latest stable release, plain
  x.y.z tags only), download caps, sha256 and `ssh-keygen -Y verify`
  against the app's release_signers, safe unpack, version check, install.sh
  run, `sweep()` and `install_kind()`, with the same behaviour and messages.
- Everything app-specific is in an `UpdateConfig`: repo, app_id, the running
  version and the package holding it, the signers file. The URLs, tarball
  name, user agent, key namespace / signer, user install folder and cache
  folder follow from them, and each can be overridden. The user agent stays
  generic ("<App>-update-check"): nothing about the user goes out.
- `Updater(config, settings, parent)`: the Qt checker (daily, only once the
  user said yes; SBC's signals and settings keys). PySide6 loads only when
  `Updater` is first used, so the rest works without Qt. ssh-keygen and
  downloads stay injectable (`run=`, `get=`) for tests.
- SBC can keep its `sbcommand.updates` names as a thin wrapper over this;
  its update tests pass unchanged that way.

## 0.7.7 (2026-12-20)

Bytes controls and dB scales. Asked for by SBC (the AE-5's Lighting page,
dB readouts).

- `mixer.Mixer.get_bytes(key)` / `set_bytes(key, data)`: a bytes control's
  value, and a write of `data` from the first byte (the rest kept; more
  than the control holds is a `ValueError`). For the ca0132 AE-5's "AE-5
  LED Strip" (300 bytes: R, G, B per LED). `set()` on a bytes control
  says to use `set_bytes()`.
- `mixer.Mixer.db_scale(key)`: a `DbScale(min_db, step_db, mute)` from the
  control's TLV (DB_SCALE, DB_MINMAX / _MUTE, inside a container), or
  None (no TLV, or DB_RANGE / DB_LINEAR). `mixer.parse_db_tlv(words, cmin,
  cmax)` is the parser.
- `testing.FakeMixer`: `get_bytes`, `set_bytes` (logged in `.writes` as
  `(name, bytes)`) and `db_scale` (from a spec's `"db": [min_db, step_db,
  mute]`).
- The fakes carry real dB scales: the ca0132 cards from a real AE-5 Plus
  (amps and Capture -90 dB at 0 in 1 dB steps, so 90 is 0 dB; Master -99;
  EQ bands -24; Wedge Angle's TLV gives degrees), and the AE-5 on our
  driver (Master -90 dB in 0.5 dB steps, Capture -90 muting, EQ and
  speaker levels -12).
- `testing.ae5` loads the fake mixer (and so `sbae9kit.mixer`, libasound)
  only for `FakeAe5Mixer` / `controls()`: a listen-only app's tests can use
  `pw_objects()` and `card_info()` without it (AudioMon checks it never
  loads the mixer).

## 0.7.6 (2026-12-20)

The AE-5 / AE-5 Plus is supported, and each card is named as itself. Asked
for by Joe (both apps name the card they find) and AudioMon.

- `boards.MODELS["ae5"]` is supported (still provisional): `find_cards()`,
  `current()` and `model_for_props()` now return an AE-5 on our driver.
  Only a driver that runs the AE-5 (0.15.0, opt-in `ae5=1`; rc1 today)
  binds it, so with older drivers nothing changes.
- `Card.short` follows the PCI subsystem as `Card.name` does: "AE-5 Plus"
  on 0x0191, "AE-5" on 0x0051 (feature word `shorts`), on either driver.
  The model's key and node prefix stay shared ("ae5"). Apps should show
  `card.name` / `card.short`, not the model's.

## 0.7.5 (2026-12-20)

The AE-5's fake from driver 0.15.0-rc1, with its real PipeWire nodes.
Snapshots from SBAE9.

- `testing.ae5.pw_objects()` gives the real profile-set nodes of an AE-5
  Plus on 0.15.0-rc1 (`fixtures/pw_ae5_live.json`, `ae5.LIVE`): the same
  names and descriptions as before, with the real params. Their rates differ
  from 0.7.4's guess: Analog Out is 44.1-96 kHz in PipeWire (Direct Mode's
  higher rates aren't in its range), and Mic In 16-96. `plus=False` names the
  plain AE-5; `index` and `pci` renumber the card.
- `ae5_controls.json` and `ae5_card.json` from rc1: the same 76 controls
  (only the card's state differed); the version reads "0.15.0-rc1", which
  `version_tuple()` takes as 0.15.0.
- The AE-9's live fixtures stay on the released 0.14.1: rc1 has the same
  controls, so they'll be re-snapshotted on the released 0.15.0.

## 0.7.4 (2026-12-20)

The AE-5's PipeWire nodes carry their formats. Asked for by SBC.

- `testing.ae5.pw_objects()` (profile set): each node has the AE-9 node's
  params (EnumFormat, PortConfig, Props, ...) with the AE-5's rates: Analog
  Out 44.1-384 kHz, Optical Out 44.1-96, Mic In 44.1-96, What U Hear
  44.1-48 (SPA ranges; the driver's exact lists are the model's rate
  features). An app's channel sliders and mic rates now have something to read.
- `FakePipeWire.add_card_objects()` keeps a node's params; it dropped them.
  `card_present()` (the AE-9) is unchanged: its nodes still have none.

## 0.7.3 (2026-12-20)

The AE-5 / AE-5 Plus on our driver, and the ca0132 fakes checked against a
real card. A fix in the mixer for both apps. AE-5 rows asked for by SBC.

- `mixer.Mixer`: every get and set starts from a cleared value. The kernel
  copies the app's buffer in, and a driver fills only what it knows (an
  IEC958 mask sets 1-2 of its 24 bytes), so `get_iec958()` returned the
  previous control's bytes in the rest: "IEC958 Playback Pro Mask" read
  Con Mask's 0xff. Seen on an AE-5 Plus on both drivers.
- `boards.MODELS["ae5"]`, for driver 0.15.0 (unreleased; experimental,
  opt-in `ae5=1`): still reserved (`supported=False`) and provisional until
  that ships. One model for the AE-5 (subsystem 0x0051) and AE-5 Plus
  (0x0191), named "Sound BlasterX AE-5". Features from the driver: no
  lighting, line-in, input select or front mic (on our driver); Headphone
  Gain (Low / Normal / High), 3 DAC filters, optical out to 96 kHz, an
  encoder, Speaker Setup, Direct Mode in stereo to 384 kHz. New feature
  words: `speaker_codes` ("ae9": its Speaker Config is the AE-9's; set on
  the AE-9 too) and `names` ({subsystem: name}). The ca0132 AE-5 row keeps
  its lighting.
- `Card.name` is the card's own name: "Sound BlasterX AE-5 Plus" on 0x0191,
  on either driver; the model's name otherwise.
- `boards.waiting(key)`: an AE-7 or AE-5 the driver doesn't run ("kernel",
  "parked" (AE-7 only), "unbound", or None), with `WAITING[key][state]`'s
  words and commands; `AE5_WAITING`, `AE5_ENABLE` ("sudo ae9-ae5-enable"),
  `AE5_STATUS`. `ae7_waiting()` is `waiting("ae7")`. Drivers before 0.15.0
  can't run an AE-5, so offer the command only with one that has it.
- `testing.ae5`, from snapshots of an AE-5 Plus on the ae5-port build:
  `FakeAe5Mixer(plus=True)` (76 controls, with the AE-9's Direct Mode /
  SBX rule), `controls()`, `card_info()`, and `pw_objects(profile=True,
  index, pci)`: the profile set's Analog Out, Optical Out, Mic In and What U
  Hear nodes (built from the AE-9's: descriptions are a guess until a card
  runs the profile set), or the real "stereo-fallback" pair with
  `profile=False`. `testing.AE5_CARD` (0x0051) and `AE5_PLUS_CARD` (0x0191)
  have PCMs 0p, 0c, 2c, 4p.
- `testing.ca0132`, checked against a real AE-5 Plus on the kernel's driver
  (7.3.9): the amps are 0-99 (`AMP_MAX`), starting at 90 (Capture at 99);
  the AE-5 has its nine jack controls; IEC958 Playback Default starts
  `[4, 0, 0, 0]`; IEC958 Playback Switch, and the AE-5's HP/Speaker Auto
  Detect, start off. Other cards' jacks are still unknown.
- `tools/snapshot_card.py --card ID` snapshots any card (by ALSA id); the
  AE-9 without it, as before.

## 0.7.2 (2026-12-16)

The fake mixer reads and writes channels as the real one does. Reported by SBC.

- `testing.FakeMixer.get()` gives channel 0 of a control with several
  channels (an int, bool or enum index), as `mixer.Mixer.get()` does; it
  gave the whole list (a ca0132 card's stereo volumes and switches read
  `[90, 90]`). `get_all()` is a test helper with every channel.
- `set()` writes every channel, clamps an integer to the control's range,
  and refuses IEC958 and bytes controls with `TypeError`, as the real one.
  `.writes` still logs the value the app asked for.

## 0.7.1 (2026-12-16)

PipeWire nodes of ca0132 cards. Asked for by SBC.

- `ae9.is_our_card(props, card)` with a card on ca0132 (`card.driver ==
  "ca0132"`) matches that card's own nodes: on `snd_hda_intel`, of that
  card (`alsa.id`, `hw:<id>`, or its number), and one of the codec's PCMs
  (0, 1, 2, 4: `ae9.CA0132_PCMS`), never an HDMI codec's, whether on another
  card or on the same one. With `card=None`, or one of our cards, nothing
  changes: other drivers' nodes never count.
- `testing.ca0132.pw_objects(model, index, card_id, pci, digital)`: a
  ca0132 card's pw-dump objects (device, analog sink and source, and an
  S/PDIF sink if asked), shaped like a real `snd_hda_intel` card's;
  `hdmi_objects()` for an HDMI sink. `FakePipeWire.add_card_objects()`
  puts them in the graph, with ports; `card_present()` leaves them be.
- `boards`: the AE-7's `direct_channels` notes that driver 0.14.1 refuses a
  6-channel open while Direct Mode is on, and that a 6-channel stream it is
  switched on under stays in the DSP until it stops (from AudioMon, via SBAE9).

## 0.7.0 (2026-12-16)

Cards on the kernel's ca0132 driver, opt-in (multi-card phase 0, for SBC).

- `boards`: a driver family per model, `model.driver` / `card.driver`:
  `"ae"` (ours) or `"ca0132"` (the kernel's). `find_cards(drivers=("ae",
  "ca0132"))` also finds the Sound Blaster Z, ZxR, Recon3D, Recon3Di, AE-5
  and AE-7 on ca0132 (`CA0132_MODELS`): cards on `snd_hda_intel` whose
  codec (`/proc/asound/<id>/codec#N`) has Vendor Id 0x11020011, picked as
  the kernel picks its quirk (`CA0132_QUIRKS`, `ca0132_identify()`): the
  PCI subsystem, then the codec's Subsystem Id (the ZxR). `card.source`
  says which ("subsys" / "codec_subsys"), and `card.codec_subsystem` holds
  the codec's id. The default (`drivers=("ae",)`) finds what it found
  before, and `MODELS` is unchanged. An unknown family raises ValueError.
  The ca0132 models are provisional: built from the kernel source, not a
  card.
- `testing`: ca0132 cards for `fake_sound_tree()` (`SBZ_CARD`,
  `ZXR_CARD`, `R3D_CARD`, `R3DI_CARD`, `AE5_CA0132`, `AE7_CA0132`). A
  card's optional 7th field is its codecs, written as `codec#N` files.
  Two cards with the same id get `_1`, `_2`, as ALSA names them.
- `testing.ca0132`: each model's controls (`controls(model)`, exact names,
  types, ranges, items and start values from the source) and
  `FakeCa0132Mixer(model)`: no driver rules (ca0132 greys nothing out),
  and the driver's refusals (the AE-7's Input Source takes two of its three
  items; an enum write past its items changes nothing). The amp ranges,
  jack controls and IEC958 start bytes aren't in the source (see the
  module).
- `testing.FakeMixer`: once closed, calls fail as the real mixer's do
  (`AlsaError(ENODEV)`, "mixer closed"; `CardLost` if the card was lost).
  `has()` and `named()` still answer.

## 0.6.0 (2026-12-16)

The live card is the default fake.

- `testing.FakeMixer()` is the whole card as the driver has it today
  (`live=True`, with the driver's Direct Mode / SBX rule), and
  `testing.FakePipeWire()` is its card profile's six nodes
  (`fixture=LIVE_FIXTURE`). The driver 0.6.8 snapshots, the defaults
  until now, are there on request: `FakeMixer(live=False)` and
  `FakePipeWire(fixture=FIXTURE)`. Their names (`WHAT_U_HEAR`, `OPTICAL`,
  `REAR_RCA`) go with `FIXTURE`; the live nodes are `LIVE_WHAT_U_HEAR`,
  `LIVE_OPTICAL` and `LIVE_REAR_RCA`.
- The live controls fixture says which interface Card Model (card) and
  the IEC958 controls (PCM device 4) are on. It matches a fresh snapshot
  of the card control for control, except Driver Health: an unreleased
  driver build has 10 values, and the fixture keeps the released 9.

## 0.5.1 (2026-12-16)

- `testing.FakeMixer`: after `lose_card()`, the fd stays readable once
  `read_events()` has handed over the pending events, as the real one
  does (a disconnected card's control device always polls ready with an
  error). A watcher on the fd now runs again and gets the `CardLost`.
  Reported by SBC.

## 0.5.0 (2026-12-15)

A lost card, designed with SBC and AudioMon (review findings 10 and 12).

- `mixer.CardLost`: an `AlsaError` (ENODEV) raised when the card is gone:
  unplugged, unbound or its driver unloaded. On an ENODEV the mixer asks
  for the card's info, which never touches the hardware: if that fails
  too, the card is gone. A card whose codecs stopped answering still
  raises a plain `AlsaError(ENODEV)` on a write, as before.
- `Mixer.lost` is set before `CardLost` is raised. The mixer then closes
  at once (its fd too: stop watching it), so it never holds up the
  card's removal. Every later call raises `CardLost`, writes included.
  A lost mixer never reopens the card: make a new one.
- `read_events()` hands over what was pending, then raises `CardLost`.
  Other read errors end the read quietly, as before. A REMOVE event for
  one control is passed on like any other event.
- `ae9.card_present(card_id)`: is `/proc/asound/<id>` there? It opens
  nothing on the card. Poll it after a `CardLost`.
- `testing.FakeMixer`: `lose_card()`, `reload_card()` (lost, and
  `.card_back` is True) and `stop_answering()` (writes fail with a plain
  ENODEV, and "Card Answering" goes off). It has `.lost` and `.card_index`.
- `testing.DRIVER_VERSION` is "0.14.1", and so is the card fixture's
  version and build id (asked for by SBC). The live fixtures match 0.14.1.

## 0.4.9 (2026-12-15)

Controls that share a name (review finding 8). The AE-9 has two "Playback
Channel Map" controls, on PCM device 0 and device 4, and the kit used to
keep only the last one.

- `mixer.Mixer` keeps every control. `by_numid` has all of them (76 on the
  AE-9 on 0.14.1). `controls[name]` is the one ALSA picks for a bare name:
  the lowest device, subdevice and index, so device 0 (it was device 4).
  `named(name)` lists all of them. `Control` has `iface`, `device`,
  `subdevice` and `index`.
- `get`, `set`, `get_iec958`, `set_iec958` and `has` take a name, a numid
  or a `Control`. A name works as before.
- `rescan()` refills the same `controls` and `by_numid` dicts.
- `testing.FakeMixer` does the same. A spec can give `iface`, `device`,
  `subdevice`, `index` and `numid`. The live fixture has both Channel Maps
  (76 controls, 75 names), the second appended, so other numids don't move.
- `tools/snapshot_card.py` records every control, with what tells
  same-name ones apart.

## 0.4.8 (2026-12-15)

Stricter copy check, from the review (the verify side of finding 7):

- `vendor.verify()` fails a draft copy: one synced with `--allow-dirty`
  from uncommitted kit files (its MANIFEST commit ends in "-dirty"). Set
  `SBAE9KIT_ALLOW_DIRTY=1` to test a draft in an app, or pass
  `allow_dirty=True`.
- `vendor.verify()` fails a `.pyc` or `.pyo` outside `__pycache__`.
  Python imports a lone `foo.pyc` even with no `foo.py`, so it could run
  code the MANIFEST doesn't cover.
- `sync_kit.py` marks "-dirty" only when `sbae9kit/` itself has
  uncommitted files. Edits elsewhere in the repo (the changelog, tests) no
  longer mark a committed kit as a draft.

## 0.4.7 (2026-12-15)

Driver 0.14.1, from SBAE9's brief and the driver source:

- `testing.mixer`: the fake follows the driver's EQ rule from 0.14.0. The
  EQ (switch, bands, pre-gain, preset) works with SBX off, unless Scout
  Mode is on; Direct Mode still greys it out. `FakeMixer(eq_alone=False)`
  gives the old rule (EQ only with SBX on). Scout Mode changes now
  re-apply the rule.
- The live fixtures were checked against an AE-9 on 0.14.1: the same 75
  controls, types, ranges and items as the 0.13.1 snapshot, so they stay.
- `boards`: the AE-7's notes for 0.14.1: Optical Out Mirror Switch (read
  the control; absent on 0.14.0), distances to 200 cm, 6-channel What U
  Hear at 48 kHz (untested), passthrough only (no encoder control). Still
  provisional: the driver calls the AE-7 experimental. No feature values
  change.

## 0.4.6 (2026-12-15)

Asked for by AudioMon:

- `ae9.is_our_card(props, card)`: a node that names its card (`alsa.id`)
  belongs to that card only. Card numbers used to be checked as well, so
  after cards were renumbered (two cards and a driver reload), a stale
  card number could claim the other card's nodes.
- `testing.FakeLinker.stop()`, like `Linker.stop()`. The fake runs each
  command at once, so there's nothing to wait for.

## 0.4.5 (2026-12-15)

- `mixer`: when libasound can't allocate, the mixer raises
  `AlsaNoMemory`. It is an `AlsaError` (an `OSError`), so the apps'
  `except OSError` handles it like any other card error, and also a
  `MemoryError`, as before. Asked for by SBC.

## 0.4.4 (2026-12-15)

Fixes from a review of the kit. No API changes, and both apps pass unchanged.

- `mixer`: a `Mixer` used after `close()` raises `AlsaError(ENODEV)` (an
  `OSError`) instead of libasound aborting the whole process. `has()`
  still answers.
- `mixer`: `Mixer.set()` refuses IEC958, BYTES and INTEGER64 controls with
  a `TypeError`. It used to write them as an integer, which corrupted an
  IEC958 control's channel status. `set_iec958()` is unchanged.
- `mixer`: calls take turns (a lock around the shared value buffers), so a
  `Mixer` can be shared between threads.
- `mixer`: `card_longname()` and `find_card()` free the names alsa-lib
  hands back (about 64 bytes leaked per call).
- `boards`, `ae9`: reading `/proc` and sysfs no longer crashes on a byte
  that isn't UTF-8, such as a USB card's name cut mid-character.
- `ae9.version_tuple()` reads "v0.14.1", "0.14.1+git5" and "0.14.1~rc1",
  and "0.14" is (0, 14, 0). "0.14.1-kit17" reads as before.
- `testing.mixer`: a test that never reads `FakeMixer` events can't hang
  on a full pipe.
- `tools/sync_kit.py` syncs only from a committed `sbae9kit/`: no
  uncommitted edits and no files git doesn't track (`--allow-dirty` for a
  test copy). It also refuses an app folder that doesn't exist.

## 0.4.3 (2026-12-09)

Two native memory leaks in `mixer`, reported by s3boun3t:

- `Mixer.close()` now frees the four ALSA objects the mixer allocates
  (element id, info, value and event), not only the control handle: about
  1.7 KB per mixer opened and closed. A second `close()` does nothing.
  If setup fails partway (an allocation or the first scan), the mixer
  frees what it had, closes the control device and raises the original
  error.
- `Mixer.rescan()` frees the control list's space even when the scan
  raises partway, and now checks the return codes of `snd_ctl_elem_list`
  and its space allocation.

## 0.4.2 (2026-12-04)

- The AE-7 as driver 0.14.0 has it: its optical out tops out at **96 kHz**
  (`optical_out_max` 96000, was 192000; the AE-7's optical converter
  reports 44.1-96 kHz). The AE-9 keeps 192 kHz. Line-In through the
  Multipurpose Input Select is experimental in 0.14.0. Everything else is
  as 0.3.14 had it: still provisional, no encoder.

## 0.4.1 (2026-12-01)

- The driver's "Card Model" control (driver 0.13.0+) in the kit, as both
  apps had it: `read_card_model(index)` (read only, `amixer cget`, never the
  kit's mixer, so listen-only apps can use it; None on older drivers or
  when amixer can't), `our_card_numbers()` (the ALSA cards bound to our
  driver, recognised or not), `card_models()` ({card number: model}) and
  `detect_cards()` (find_cards() told each card's Card Model, so a card
  only its Card Model names is found). In `boards`, through `ae9`.
  `current()` and `card_id()` don't ask amixer: unchanged.
- `testing.fake_card_models(models)` / `real_card_models()`: Card Model
  answers for tests, without amixer.

## 0.4.0 (2026-12-01)

The whole card, as driver 0.13.1 has it, taken from a real AE-9: an opt-in
fake for tests. **Nothing changes by default**: `FakeMixer()` and
`FakePipeWire()` are still driver 0.6.8's card with the drop-in names, so
apps move to the live card test by test; a later kit can flip the default.

- `testing.mixer`: `FakeMixer(live=True)` is the live card's 75 controls
  (`LIVE_CONTROLS`: Card Model, Card Answering, Driver Health, Optical Out,
  IEC958, Mic Gain, Headphone Profile, the head unit's plugs, DAC Filter,
  ...), with the driver's one inactive rule on (`driver_rules=`): with Direct
  Mode on, SBX and the speaker controls grey out and an SBX write is refused
  (snaps back with a value event); FX, EQ and Scout Mode also need SBX on; a
  change sends an INFO event. The snapshot keeps the mode the card was in
  (DSP mode, SBX on): set the one a test needs with `direct_mode(sbx=)` or
  `dsp_mode(sbx=)`. Also `apply_driver_rules()`, `dsp_stage(name)`,
  `DIRECT`, `SBX`.
- On any FakeMixer: `get()` on an IEC958 control returns an int, as the real
  mixer does; `add_*()` replaces a control it already has, keeping its numid.
- `testing.pipewire`: `FakePipeWire(fixture=LIVE_FIXTURE)` is the live
  card's PipeWire objects: its card profile's device and six nodes, with
  Rear RCA In and Optical Out on by default, named `LIVE_OPTICAL`,
  `LIVE_WHAT_U_HEAR`, `LIVE_REAR_RCA` (`alsa_input.pci-0000_06_00.0.*`).
- `testing.card_info()` (the live card's driver version, module options,
  PCMs) and `testing.DRIVER_VERSION` ("0.13.1").
- `tools/snapshot_card.py OUT_DIR`: snapshot the real card (read-only) to
  refresh the live fixtures.

## 0.3.14 (2026-12-01)

- The AE-7 by driver 0.14 (kit 14; still provisional: its speaker setup and
  optical out aren't tested on a card yet): `speaker_setup` True (levels cut
  only, max 0 dB: the control's own range says so), `optical_out_max`
  192000 (PCM 4, silent while Direct Mode plays 44.1 / 88.2 kHz), and
  `dsp_rates` 44.1 / 48 / 88.2 / 96 kHz (48 only at the driver's test
  levels). `encoder` stays False: no Dolby / DTS encoder yet, so an Encoder
  page goes by this feature, not by PCM 4 existing. `mic_rates` stays the
  checked 44.1 / 48 / 96 (the driver also offers 16 and 88.2 as test rates).
- `testing.AE7_CARD` has PCM 4p (optical out) again.

## 0.3.13 (2026-11-24)

- `ae7_waiting()` moves into the kit (it was the same in both apps), with
  driver 0.13.0-rc3's new state: an AE-7 the driver doesn't run is
  `"kernel"` (on the kernel's snd_hda_intel: support off), `"parked"` (on
  no driver, with a park file `/etc/udev/rules.d/00-ae7-park.rules` or
  `/etc/modprobe.d/ae7-park.conf`: support off, kept away from the
  kernel's driver, which hangs the PC at boot on ASMedia-bridged AE-7s),
  `"unbound"` (on no driver, no park file: enabling isn't finished), or
  None. Reads under `ROOT` like the rest of `boards`.
- Shared wording: `AE7_WAITING[state]` = (one sentence, the command to
  offer, reboot after it), with `AE7_ENABLE` (`sudo ae9-ae7-enable`) and
  `AE7_STATUS` (`ae9-ae7-enable --status`). `AE7_PCI`, `AE7_PARK_FILES`.
- `testing.fake_ae7_pci(root, driver=None, parked=False)`: a fake AE-7 PCI
  device and park files.

## 0.3.12 (2026-11-24)

- The AE-7 by driver kit 11 (ae7-k11, still provisional until driver
  0.13.0): no DSD, no encoder, no optical out (`optical_out_max` None). Its
  DAC Filter items match `dac_filter_names`.
- New features: `speaker_setup` (Bass Redirect, levels, distances: AE-9 yes,
  AE-7 no) and a rate model: `dsp_rates`, `direct_rates`, `direct_channels`,
  `mic_rates`, `whu_rates`, `formats`. The AE-7: DSP 48 kHz only; Direct 44.1
  to 384 kHz without 176.4, stereo; mic 44.1 / 48 / 96; What U Hear 44.1 /
  48; S32_LE only. On the AE-9 they are None: the apps keep their own
  driver-version logic.

## 0.3.11 (2026-11-21)

- `MODELS` wording from Creative's Sound Blaster Command support notes
  (via SBC): the AE-9 has no Lighting page (`lighting` False; only the AE-5
  has one). New features `encoder` (AE-9, AE-7; not the plain AE-5),
  `aux_in` (AE-9), `line_in`, `input_select` (AE-7, AE-5), `front_mic`
  (AE-5), `hp_gain_names` (AE-7, AE-5: Low / Normal / High) and
  `dac_filter_names` (AE-7; a DAC Filter control's own items always win).
  The AE-5's `optical_out_max` is 96000.

## 0.3.10 (2026-11-20)

- Multi-card groundwork (AE-9 now, AE-7 later), one detection for both apps.
  New `sbae9kit.boards`, used through `ae9`: `find_cards()`, `find_card(prefer=)`,
  `current()` / `refresh()` (cached), `card_id()` ("AE9" when nothing is found,
  so an AE-9 machine behaves as before). Only cards bound to
  snd-hda-codec-creative-ae9 count, never the in-tree snd_hda_intel. Each card
  is identified by its ALSA id, else its long/short name, else its PCI
  subsystem (0x0071 AE-9, 0x0081 AE-7, 0x0051 / 0x0191 AE-5, reserved). A
  future "Card Model" control can come first (`card_model=`).
- `Card`: index, id, model, longname, subsystem, source; `hw(dev)`, `proc`,
  `has_pcm("4p")`, and short / name / key / features from its `Model`.
  `MODELS`: AE-9, AE-7 (provisional) and AE-5 (reserved, provisional) with name, short, pci_devices,
  key, node_prefix and wording-level features (head_unit, optical_in,
  direct_51, dsd, hp_gain, dsp_51_analog, optical_out_max, dac_filters,
  lighting). The controls and PCMs decide what a card can do; the features
  only word it.
- `ae9.is_our_card(props, card=None)`: a PipeWire node of any of our cards
  (or of `card`). A node from another driver never counts. `is_ae9` is now
  an alias. `input_kind` / `output_kind` know `hw:AE7,N` too, and
  PipeWire's numeric `hw:<index>,N` when the node's driver is ours.
  `has_capture_pcm` / `pcm_open_at` default to the detected card, and read
  under the same root as `Card.proc` (a fake tree in tests).
- `testing.fake_sound_tree(root, cards)` with `AE9_CARD`, `AE7_CARD`,
  `AE7_INTREE`, `AE5_CARD`, `HDMI_CARD` and `USB_CARD`: fake /sys and /proc
  for detection tests.

## 0.3.9 (2026-11-18)

- `ae9.reload_notice_path()` / `ae9.reload_notice_active()`: driver
  0.12.13's ae9-reload notice, shared instead of written twice (SBC's
  `card.py`, AudioMon's `driverstate.py`). `$XDG_RUNTIME_DIR/ae9-reload` (or
  `/run/user/<uid>/ae9-reload`) holds a PID; it counts while that PID is
  alive in /proc. An empty or unreadable notice counts for
  `RELOAD_NOTICE_MAX_S` (120 s) by its mtime, then is ignored. Plain
  functions, no Qt, no state, read-only (fine for listen-only apps).
- `testing.write_reload_notice(path, pid=None, age_s=0)` and
  `testing.dead_pid()`: a fake notice (live, stale, empty or back-dated).

## 0.3.8 (2026-11-08)

- `ae9.output_kind()`: tells the AE-9's separate optical output (driver
  0.12.0, hw:AE9,4: `alsa_output.pci-<addr>.optical_out`, or the old
  drop-in's `alsa_output.ae9_optical`) from the main output, so an app
  never takes the optical sink for its speakers / headphones.
- `Mixer.get_iec958()` / `set_iec958()`: an IEC958 control's 24 channel-status
  bytes (driver 0.12.0's "IEC958 Playback Default" on the optical output:
  AES0 bit 1 = non-audio passthrough). `TYPE_IEC958`; the fake mixer has
  them too, with `add_iec958()`.
- `testing.FakePipeWire(optical_out=True)`: the fake card gets driver
  0.12.0's Optical Out sink (`testing.OPTICAL_OUT`, hw:AE9,4), off by
  default. It comes before the main sink in pw-dump, so a test catches an
  app that takes the first AE-9 sink for its output.

## 0.3.7 (2026-11-08)

- The fake AE-9's "DAC Filter" follows driver 0.11.0: the seven ES9038Q2M
  filters with the Creative app's names, Apodizing Fast Roll Off (Windows'
  startup filter, the default) first. Was Default / Fast / Slow.

## 0.3.6 (2026-11-07)

- `ae9` knows driver 0.10.1's Rear RCA In (the head unit's rear RCA jacks,
  hw:AE9,3, node `alsa_input.ae9_rear_rca` from config/ae9-rear-rca-in.conf):
  `EXTRA_INPUTS["rear_rca"]`, and `input_kind` returns "rear_rca" for it.
  Before, it was taken for the mic.
- The fake AE-9 can add Rear RCA In (`FakePipeWire(rear_rca=True)`, level
  `rear_rca_db`, `testing.REAR_RCA`). It's off by default.

## 0.3.5 (2026-11-06)

- `ae9.is_ae9` skips virtual nodes (`node.virtual`): echo-cancel,
  filter-chain and loopback nodes named after the card (the driver's
  WebRTC voice config makes "ae9_voice" / "ae9_voice_ref") were taken for
  the card's own sink and mic.

## 0.3.4 (2026-11-06)

- `testing.mixer` and the kit's tests use the driver's new jack names: the
  head unit's plug switches are "Head Unit 3.5mm Phones Plugged" and
  "Head Unit 3.5mm Mic Plugged", and the mic's desktop name is
  "AE-9 Head Unit Mic / Aux". (The 0.6.8 control snapshot has no plug
  switches, so it's unchanged.)

## 0.3.3 (2026-11-06)

- `testing`: the fake card names the head unit's input as the driver's
  desktop names do: "AE-9 Head Unit Mic / Aux" (the XLR/TRS and 3.5 mm mic
  jacks share it; it was "Mic / Line In"). Node names are unchanged.
  `testing.MIC_DESC` holds it.

## 0.3.2 (2026-11-06)

- `testing`: What U Hear now plays the output back at the same level (0 dB).
  The earlier -3.1 dB was a misreading: a -20 dBFS-peak sine's RMS is -23 dB.
  The driver confirms What U Hear is level-exact, and AudioMon measured
  within 0.1-0.3 dB of the output on the real card.
- `testing`: the Optical In notes now say what really happens with no light:
  the driver refuses the capture and PipeWire's node carries on with silence.

## 0.3.1 (2026-11-06)

- `palettes`: each palette has its own `METER_ZONES` (normal, high, over).
  Albino's came from its coral meter gradient, so all three were nearly the
  same shade and a normal level already looked like a warning; it now uses
  its green, gold and a deeper red. Command, Helix and Wololo keep the same
  colours as before. Spotted by SbAe9-AudioMon on its meters.

## 0.3.0 (2026-11-06)

- `testing.mixer`: SBC's fake ALSA mixer for control apps' tests, from a
  snapshot of the real card's controls (`testing/fixtures/ae9_controls.json`,
  driver 0.6.8). Writes come back as change events like the real card's, and
  changes "from elsewhere" (the knob, alsamixer) arrive the same way.
  - New: controls can be greyed out (`set_inactive`): they keep their
    value, still write, and send an INFO event, the way the driver greys
    the effects out with SBX off.
  - `add_bool` / `add_enum` for controls newer drivers have (read-only ones
    too), `set_items`, `remove`.
  - It imports `sbae9kit.mixer`, so listen-only apps leave it alone.

## 0.2.0 (2026-11-06)

- `testing`: the fake AE-9 both apps test against, from SbAe9-AudioMon's rig.
  - A fake PipeWire graph built from the real-machine snapshot (now in
    `testing/fixtures/`), with ports and links in pw-dump's format.
  - Running / idle / suspended states that honour `node.passive`.
  - What U Hear following the output (3.1 dB lower until 0.3.2), and a silent-restart
    switch to fake the bug.
  - Optical In sending digital silence when dark, as the real card does.
  - The card dropping off and coming back.
  - A `run()` dispatcher for PipeWire commands (`pw-dump`, `pw-link` built
    in, others via `handle()`), a fake `pw-link` worker and fake `pw-record`
    meters.
  - Harness helpers: `isolate()` (temp XDG folders), `block_subprocesses()`
    and one `TIME_SCALE` for every modelled wait.
  - Room for SBC's fake ALSA mixer as `testing/mixer.py`.

## 0.1.0 (2026-11-06)

First cut, pulled together from the two apps.

- `ae9`: one AE-9 detection for both apps (SBC's card-name check and
  AudioMon's node-name / ALSA path / object path check, merged; the apps'
  own `sbae9-*` nodes never count), input kinds, driver version and options,
  hw_params readers.
- `mixer`: SBC's ctypes ALSA binding.
- `palettes`, `glass`, `desktop`, `frame`: SBC's palettes, Glass, UI scale,
  XWayland choice, WM_CLASS fix, relaunch (now with a hook to run first) and
  frameless window parts, made app-neutral.
- `tools/sync_kit.py` and the vendored-copy check; `tools/make_icons.py`
  for any app id.
