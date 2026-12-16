#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Snapshot the real AE-9 for the fake one in sbae9kit.testing. Read-only:
it reads ALSA controls and runs pw-dump, and never writes to the card.

    python3 tools/snapshot_card.py OUT_DIR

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


def controls():
    idx = mixer.find_card(ae9.CARD_ID, "AE-9", "AE9")
    if idx < 0:
        sys.exit("no AE-9 found")
    m = mixer.Mixer(idx)
    out = []
    try:
        for c in sorted(m.by_numid.values(), key=lambda c: c.numid):   # same-name ones too
            if c.type == mixer.TYPE_IEC958:
                value = list(m.get_iec958(c))
            elif c.type in (mixer.TYPE_BOOLEAN, mixer.TYPE_INTEGER, mixer.TYPE_ENUMERATED):
                value = m.get(c)
            else:
                value = None
            spec = {"name": c.name, "type": c.type, "count": c.count, "min": c.min,
                    "max": c.max, "items": list(c.items), "writable": c.writable,
                    "inactive": c.inactive, "value": value}
            # what tells same-name controls apart, when it isn't the default
            for key, default in (("iface", mixer.IFACE_MIXER), ("device", 0), ("subdevice", 0), ("index", 0)):
                if getattr(c, key) != default:
                    spec[key] = getattr(c, key)
            out.append(spec)
    finally:
        m.close()
    return out


def pipewire():
    objs = json.loads(subprocess.run(["pw-dump"], capture_output=True, text=True,
                                     check=True, timeout=10).stdout)
    ids = set()
    for o in objs:
        props = (o.get("info") or {}).get("props") or {}
        if o.get("type", "").endswith(("Node", "Device")) and ae9.is_ae9(props):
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


def card():
    params = {}
    if os.path.isdir(ae9.MODULE_PARAMS):
        for p in sorted(os.listdir(ae9.MODULE_PARAMS)):
            params[p] = ae9.module_param(p)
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


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    for name, data in (("ae9_controls.json", controls()), ("pw_ae9.json", pipewire()),
                       ("card.json", card())):
        with open(os.path.join(out, name), "w") as f:
            json.dump(data, f, indent=1)
            f.write("\n")
        print(f"{name}: {len(data)} entries")


if __name__ == "__main__":
    main()
