# SPDX-License-Identifier: GPL-2.0-only
"""The AE-5 / AE-5 Plus on our driver, for tests (kit 0.7.3).

The driver runs the AE-5 from 0.15.0 (unreleased), opt-in (ae5=1); until
then boards.MODELS["ae5"] is reserved (supported=False): find it with
find_cards(supported_only=False). Snapshots of an AE-5 Plus on the ae5-port
build (6999f7d, 2026-12-20; tools/snapshot_card.py --card AE5):

    fixtures/ae5_controls.json    CONTROLS: all 76 mixer controls, idle, DSP
                                  mode, SBX off (FakeAe5Mixer())
    fixtures/pw_ae5_fallback.json FALLBACK: PipeWire without the AE-5's profile
                                  set (no creative-ae5.conf installed): its
                                  generic "stereo-fallback" sink and source
    fixtures/ae5_card.json        card_info(): driver, module options, PCMs

The controls are the AE-9's driver's, without the head unit (PCM Bit Depth,
Head Unit Display / Auto Switch / jacks / Phantom Power), plus Headphone
Gain (Low / Normal / High), four "Card ... Plugged" jacks and Noise
Reduction Capture Volume. The driver's Direct Mode / SBX rule is the same,
so FakeAe5Mixer keeps FakeMixer's driver rules.

pw_objects() gives the nodes the profile set (creative-ae5.conf, driver
0.15.0) makes: Analog Out (hw:AE5,0), Optical Out (4), the rear Mic In (0)
and What U Hear (2). Built from the AE-9's real nodes with the AE-5's names
and devices, and the AE-9 nodes' params (formats, channel map, volumes)
with the AE-5's rates (kit 0.7.4): no AE-5 had the profile set installed
yet, so node descriptions are a guess; pw_objects(profile=False) is the real
fallback.
"""

import json
import os

from .mixer import FakeMixer, load_controls

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures")
CONTROLS = "ae5_controls.json"
FALLBACK = "pw_ae5_fallback.json"
BUILD = "ae5-port 6999f7d"     # the driver build the fixtures come from (version string 0.14.1)
NAME, PLUS_NAME = "Sound BlasterX AE-5", "Sound BlasterX AE-5 Plus"

# the profile set's nodes: (AE-9 template node's profile name and media class,
# the AE-5's profile name, PCM device, description, ACP profile device, the
# rates its EnumFormat offers (min, max: SPA's range; the driver's own lists
# are boards.MODELS["ae5"]'s dsp/direct_rates, mic_rates, whu_rates))
_PROFILE_NODES = (
    ("analog-stereo", "Audio/Sink", "analog-stereo", 0, "AE-5 Analog Out", 0, (44100, 384000)),
    ("optical_out", "Audio/Sink", "optical_out", 4, "AE-5 Optical Out", 1, (44100, 96000)),
    ("analog-stereo", "Audio/Source", "analog-stereo", 0, "AE-5 Mic In", 2, (44100, 96000)),
    ("what_u_hear", "Audio/Source", "what_u_hear", 2, "AE-5 What U Hear", 3, (44100, 48000)),
)
SINK = "alsa_output.pci-0000_05_00.0.analog-stereo"            # hw:AE5,0
OPTICAL_OUT = "alsa_output.pci-0000_05_00.0.optical_out"       # hw:AE5,4
MIC = "alsa_input.pci-0000_05_00.0.analog-stereo"              # hw:AE5,0
WHAT_U_HEAR = "alsa_input.pci-0000_05_00.0.what_u_hear"        # hw:AE5,2
FALLBACK_SINK = "alsa_output.pci-0000_05_00.0.stereo-fallback"
FALLBACK_SOURCE = "alsa_input.pci-0000_05_00.0.stereo-fallback"


def _load(name):
    with open(os.path.join(FIXTURES, name)) as f:
        return json.load(f)


def controls(plus=True):
    """The control specs (FakeMixer's spec=). `plus`: Card Model reads
    "Sound BlasterX AE-5 Plus" (the snapshot's card), else "... AE-5"."""
    specs = load_controls(CONTROLS)
    if not plus:
        for s in specs:
            if s["name"] == "Card Model":
                s["items"] = [NAME]
    return specs


def card_info():
    """The snapshot's driver facts: {"card_id", "driver", "longname",
    "version", "srcversion", "params", "pcms", "build"}."""
    return _load("ae5_card.json")


class FakeAe5Mixer(FakeMixer):
    """FakeMixer with the AE-5's controls (CONTROLS). `plus`: as controls()."""

    def __init__(self, idx=0, plus=True, **kw):
        super().__init__(idx, spec=controls(plus), **kw)


def _swap(value, pci, plus):
    """An AE-9 template prop, made the AE-5's (strings only)."""
    if not isinstance(value, str):
        return value
    name = PLUS_NAME if plus else NAME
    for a, b in (("Creative Labs Sound Blaster AE-9 at 0xfbf04000 irq 44",
                  f"Creative Labs {name} at 0xfc504000 irq 44"),
                 ("Sound Blaster AE-9", name), ("AE-9", "AE-5"), ("AE9", "AE5"),
                 ("0000_06_00.0", pci), ("0000:06:00.0", pci.replace("_", ":"))):
        value = value.replace(a, b)
    return value


def pw_objects(profile=True, index=0, pci="0000_05_00.0", plus=True):
    """The AE-5's PipeWire device and nodes, for FakePipeWire.add_card_objects().
    `profile`: the profile set's four nodes (driver 0.15.0, see above);
    False: the real stereo-fallback pair (no profile set installed).
    `index`: the ALSA card number."""
    real = _load(FALLBACK)
    device = next(o for o in real if o["type"] == "PipeWire:Interface:Device")
    out = [json.loads(json.dumps(device))]
    _card_numbers(out[0]["info"]["props"], index)
    if not profile:
        for o in real:
            if o["type"] == "PipeWire:Interface:Node":
                n = json.loads(json.dumps(o))
                _card_numbers(n["info"]["props"], index)
                out.append(n)
        return out
    template = {}
    with open(os.path.join(FIXTURES, "pw_ae9_live.json")) as f:
        for o in json.load(f):
            p = (o.get("info") or {}).get("props") or {}
            if o["type"] == "PipeWire:Interface:Node":
                template[(p.get("device.profile.name"), p.get("media.class"))] = o
    for prof9, cls, prof, dev, desc, acp, (lo, hi) in _PROFILE_NODES:
        src = template[(prof9, cls)]
        props = {k: _swap(v, pci, plus) for k, v in src["info"]["props"].items()}
        props.update({
            "alsa.device": dev,
            "api.alsa.path": f"hw:{index},{dev}", "device.profile.name": prof,
            "node.description": desc, "node.nick": desc, "card.profile.device": acp,
            "object.path": f"alsa:acp:AE5:{acp}:{'playback' if cls == 'Audio/Sink' else 'capture'}",
        })
        _card_numbers(props, index)
        # the template's params (formats, channel map, volumes: kit 0.7.4),
        # with the AE-5's rates
        params = json.loads(json.dumps(src["info"].get("params") or {}))
        for f in params.get("EnumFormat", []):
            f["rate"] = {"default": 48000, "min": lo, "max": hi}
        out.append({"id": src["id"], "type": src["type"],
                    "info": {"props": props, "params": params}})
    return out


def _card_numbers(props, index):
    for k in ("alsa.card", "api.alsa.card", "api.alsa.pcm.card"):
        if k in props:
            props[k] = index
    path = str(props.get("api.alsa.path", ""))
    if path.startswith("hw:") and "," not in path:
        props["api.alsa.path"] = f"hw:{index}"
