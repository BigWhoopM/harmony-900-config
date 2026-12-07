# Send us your config dump — help the format reverse engineering

More Harmony models = more verified format knowledge = the tools (custom devices,
raw IR waveforms, volume roles) work for **everyone**. If you own a Harmony remote,
your config dump helps — and creating one is **read-only and safe** (it changes
nothing on the remote).

## What we need (in a GitHub issue, label `dump`)

1. **Your config dump** — a `.EZHex` file (~50–100 KB), attach it to the issue.
2. **Identity output** — paste the result of `concordance -i` (model, firmware,
   hardware version).
3. **Your OS** and how you created the dump.
4. Optional: anything unusual (RF blaster/extender, learned codes, …).

## Privacy — read this before attaching

Your dump contains **your** device names, activity names, channel favorites,
RF-blaster GUIDs and usage counters. Ground rules:

- Dumps attached to issues are **public**.
- **We never republish raw dumps** in this repository — only format findings
  derived from them (structure, checksums, layouts), unless you explicitly agree.
- Not comfortable? Open the issue **without** the attachment and describe your
  model — or contact the maintainer first.
- You can inspect your own dump before sending:
  `python3 tools/harmony_tool.py inspect your-dump.EZHex` (lists devices,
  activities, commands — no personal data leaves the file unless you attach it).

## How to create the dump

### Linux (easiest)

```bash
sudo apt install concordance          # Ubuntu/Debian (or your distro's package)
# Plug in the remote via USB (remove it from any charging cradle first):
concordance -i                        # identity: model, firmware, hardware
concordance -c my-dump.EZHex          # dump — READ-ONLY, safe
```

**Known issue:** the distro concordance 1.5 has an old buffer bug — `concordance -i`
can crash on remotes with large configs. If that hits you, build from source
(https://github.com/jaymzh/concordance, see INSTALL.linux) and/or open an issue —
the fix is a one-line buffer size in `libconcord/remote_z.cpp` (Rsp buffer 60 → 1600,
plus a ParseParams bound `n < 32`); we can also provide a patched binary on request.

Notes for USB networking: the remote (900/1100 generation) speaks IP over USB
(169.254.x.x, DHCP). If `concordance` can't reach it, check `lsusb` for
`046d:c11f` and give the host a static `169.254.1.1/16` address on the USB
interface (our `tools/fb_net_setup.sh` automates this on Linux).

### Windows

1. Download **concordance-1.5-installer.exe** from
   https://github.com/jaymzh/concordance/releases (v1.5).
2. Plug in the remote, open a command prompt, run:
   ```
   concordance -i
   concordance -c my-dump.EZHex
   ```
3. Caveat: per the libconcord support table, some models are "Not working" on
   Windows. If it fails there, try a Linux machine or live stick — the dump
   itself is OS-independent.

### macOS

Limited: some models are not supported on Mac (per the support table). Best-effort
path is building from source; otherwise a Linux live stick works. Open an issue if
you want Mac help — we'll figure it out together.

## Which models are we looking for?

All of them — the more, the better. Verified so far: **Harmony 900** (format fully
decoded, custom-device tooling tested on hardware). In progress: **Harmony 1100**.
Especially interesting: 1000, 950, 890/895, One/650/670/700 series, 525/545/350,
Xbox variants, and anything with an RF blaster/extender.

## Not the same as the IR-code archive (Afterglow)

The community's [harmony-ir-archive](https://github.com/harmonic-afterglow)
(afterglow-src `logitech_archive.py`/`harmony_archive.py`) archives **Logitech's IR
code database** — device codes, protocols, waveforms ("what a remote *can* send").
This repo collects **user configs** (`.EZHex`: activities, button mapping, learned
codes, structure — "what a remote *is set up to do*"). Nobody has archived the latter
at scale, and the format knowledge in it is what makes custom-device tooling possible.
The two are complementary, not redundant.

## After the dump

We run `harmony_tool.py inspect` + `validate` on it, compare structure against the
900, and report findings back in the issue. If the container matches, the existing
tools (add-device, volume roles) should work on your model too — and your issue
helps the next person with the same remote.
