#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Snapshot the real AE-9 for the fake one in sbae9kit.testing. Read-only:
it reads ALSA controls and runs pw-dump, and never writes to the card.
No root needed.

    python3 tools/snapshot_card.py [--card ID] OUT_DIR

--card ID snapshots another card by its ALSA id (AE7, AE5, or "Creative" for
a card on the kernel's ca0132 driver). The files are then named by the id in
lower case (ae5_controls.json, pw_ae5.json); card.json also records the
card's kernel driver. Without it: the AE-9, as below.

writes into OUT_DIR:
    ae9_controls.json   every mixer control (FakeMixer's format: name, type,
                        count, min, max, items, writable, inactive, value;
                        an IEC958 value is its 24 status bytes)
    pw_ae9.json         the AE-9's PipeWire objects from pw-dump (devices,
                        nodes, ports, and links touching them)
    card.json           driver version, module options, PCM devices
Review the diff against sbae9kit/testing/fixtures before copying them in.
"""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sbae9kit import ae9, mixer  # noqa: E402


CARD = None   # --card ID; None = the AE-9


def card_index():
    idx = mixer.find_card(CARD) if CARD else mixer.find_card(ae9.CARD_ID, "AE-9", "AE9")
    if idx < 0:
        sys.exit(f"no {CARD or 'AE-9'} card found")
    return idx


def controls():
    m = mixer.Mixer(card_index())
    out = []
    try:
        for c in sorted(m.by_numid.values(), key=lambda c: c.numid):   # same-name ones too
            if c.type == mixer.TYPE_IEC958:
                value = list(m.get_iec958(c))
            elif c.type in (mixer.TYPE_BOOLEAN, mixer.TYPE_INTEGER, mixer.TYPE_ENUMERATED):
                value = m.get(c)
            else:
                value = None
            items = list(c.items)
            if c.name == "Headphone Profile":    # hp_custom's names are the user's (kit 0.9.0)
                items = [_custom_name(i, it, items) for i, it in enumerate(items)]
            spec = {"name": c.name, "type": c.type, "count": c.count, "min": c.min,
                    "max": c.max, "items": items, "writable": c.writable,
                    "inactive": c.inactive, "value": value}
            if c.type == mixer.TYPE_INTEGER:   # its dB scale from the TLV (kit 0.8.3)
                db = m.db_scale(c)
                if db:
                    spec["db"] = [db.min_db, db.step_db, db.mute]
            # what tells same-name controls apart, when it isn't the default
            for key, default in (("iface", mixer.IFACE_MIXER), ("device", 0), ("subdevice", 0), ("index", 0)):
                if getattr(c, key) != default:
                    spec[key] = getattr(c, key)
            out.append(spec)
    finally:
        m.close()
    return out


def _on_card(props, idx):
    """A --card node or device: its ALSA card number or id is the card's."""
    num = props.get("alsa.card", props.get("api.alsa.card"))
    return (num is not None and str(num) == str(idx)) or props.get("alsa.id") == CARD


def pipewire():
    objs = json.loads(subprocess.run(["pw-dump"], capture_output=True, text=True,
                                     check=True, timeout=10).stdout)
    idx = card_index() if CARD else None
    ids = set()
    for o in objs:
        props = (o.get("info") or {}).get("props") or {}
        mine = _on_card(props, idx) if CARD else ae9.is_ae9(props)
        if o.get("type", "").endswith(("Node", "Device")) and mine:
            ids.add(o["id"])
    for o in objs:   # ports of those nodes
        props = (o.get("info") or {}).get("props") or {}
        if o.get("type", "").endswith("Port") and props.get("node.id") in ids:
            ids.add(o["id"])
    keep = []
    for o in objs:
        info = o.get("info") or {}
        if o["id"] in ids or (o.get("type", "").endswith("Link") and
                              ({info.get("output-node-id"), info.get("input-node-id")} & ids)):
            keep.append(o)
    return keep


def _custom_name(i, item, items):
    """The profile list ends with the four custom slots: their default names."""
    first = len(items) - 4
    return f"Custom {i - first + 1}" if i >= first else item


def _params():
    """The module options, hp_custom cleared (the user's headphone names)."""
    params = {p: ae9.module_param(p) for p in sorted(os.listdir(ae9.MODULE_PARAMS))}
    if "hp_custom" in params:
        params["hp_custom"] = ""
    return params


def card():
    if CARD:
        return other_card()
    params = _params() if os.path.isdir(ae9.MODULE_PARAMS) else {}
    base = f"/proc/asound/{ae9.CARD_ID}"
    pcms = sorted(p for p in os.listdir(base) if p.startswith("pcm")) if os.path.isdir(base) else []
    info = {}
    for p in pcms:
        try:
            with open(f"{base}/{p}/info") as f:
                info[p] = dict(ln.split(": ", 1) for ln in f.read().splitlines() if ": " in ln)
        except OSError:
            pass
    return {"version": ae9.module_version(), "srcversion": ae9.module_srcversion(),
            "params": params, "pcms": info}


def _pcm_info(base):
    pcms = sorted(p for p in os.listdir(base) if p.startswith("pcm")) if os.path.isdir(base) else []
    info = {}
    for p in pcms:
        try:
            with open(f"{base}/{p}/info") as f:
                info[p] = dict(ln.split(": ", 1) for ln in f.read().splitlines() if ": " in ln)
        except OSError:
            pass
    return info


def other_card():
    """card.json for --card: the kernel driver and its version, the module's
    options (our driver's only; snd_hda_intel's are global), and the PCMs."""
    idx = card_index()
    try:
        driver = os.path.basename(os.readlink(f"/sys/class/sound/card{idx}/device/driver"))
    except OSError:
        driver = ""
    out = {"card_id": CARD, "driver": driver, "longname": mixer.card_longname(idx)}
    if os.path.isdir(ae9.MODULE_PARAMS) and driver != "snd_hda_intel":
        out.update(version=ae9.module_version(), srcversion=ae9.module_srcversion(),
                   params=_params())
    out["pcms"] = _pcm_info(f"/proc/asound/card{idx}")
    return out


def main():
    global CARD
    args = sys.argv[1:]
    if len(args) == 3 and args[0] == "--card":
        CARD, args = args[1], args[2:]
    if len(args) != 1:
        sys.exit(__doc__)
    out = args[0]
    key = CARD.lower() if CARD else "ae9"
    os.makedirs(out, exist_ok=True)
    for name, data in ((f"{key}_controls.json", controls()), (f"pw_{key}.json", pipewire()),
                       ("card.json", card())):
        with open(os.path.join(out, name), "w") as f:
            json.dump(data, f, indent=1)
            f.write("\n")
        print(f"{name}: {len(data)} entries")


if __name__ == "__main__":
    main()
