# Experimental F36 ID6 / 6WA coexistence

**Status: investigation and read-only preflight. Not a co-install release.**
Do not install both packages by bypassing their current mutual exclusion. No
vehicle or firmware version has been validated by this branch.

## Target and scope

- BMW 4 Series Gran Coupé F36, model year 2018, NBT Evo ID6, 6WA and factory HUD.
- Keep the working BMW CarPlay activation and original BMW navigation intact.
- Both CarPlay Advanced Settings and Android Auto installed, with HUD turn-by-turn
  guidance from the selected phone projection. Preserve BMW navigation and safety
  messages. No simultaneous projection or arbitrary HUD drawing.
- Exact NBTevo release, HMI build, current installations, SSH status, and separate
  HUD baselines are unknown; confirm before considering a candidate package.

The installer baseline is commit `e31095d444521cb9a0debc12ede3a68afcf91b37`.
It pins [CarPlay Advanced Settings 1.5.3](https://github.com/st1ng/nbtevo-carplay-advanced/releases/tag/v1.5.3)
and [NBT-AAD 1.9.133](https://github.com/Sq00ky/Supra-iDrive6-Android-Auto/releases/tag/v1.9.133).
The packages have their own PolyForm Noncommercial license; do not combine their
code into the GPL installer or redistribute rebuilt packages under its license.

## Source audit

| Component | Observed behavior at the pinned baseline | Implication |
| --- | --- | --- |
| `src/nbtevo.rs`, `run`, `aa_installed` | CarPlay Advanced install refuses if manual AA binary/plugin exists. ID6 normally selects `hud` mode. | Removing the condition is not a compatibility fix. |
| `src/evoaa.rs`, `install`, `state` | Android Auto install refuses when the CarPlay Advanced plugin directory exists. | Retain this gate until the runtime and recovery tests pass. |
| [CPA `plugin/boot.sh`](https://github.com/st1ng/nbtevo-carplay-advanced/blob/v1.5.3/plugin/boot.sh), [`src/rghud.cpp`](https://github.com/st1ng/nbtevo-carplay-advanced/blob/v1.5.3/src/rghud.cpp) | HUD-only mode draws from the `mm-ipod` process; a boot hook sets path-manager links. | No full-mode HMI patch is necessary for initial ID6 work. The cleanup path matters even after a crash. |
| [CPA `src/hud.h`](https://github.com/st1ng/nbtevo-carplay-advanced/blob/v1.5.3/src/hud.h#L2263-L2292) | The MOST renderer temporarily yields when another client covers its picture; its cover timeout can eventually allow drawing again. | This is not a mutual-exclusion contract with AA. |
| [AA `nav_core.cpp`](https://github.com/Sq00ky/Supra-iDrive6-Android-Auto/blob/v1.9.133/milestone-7/src/cluster/nav_core.cpp#L944-L1053) | Navigation, media title and clock are independent ways to use the cluster. The OEM navigation yield path stops sending. | Stopping AA navigation alone does not necessarily stop all AA cluster writes. |
| [AA `hud6wa_display.cpp`](https://github.com/Sq00ky/Supra-iDrive6-Android-Auto/blob/v1.9.133/milestone-7/src/cluster/hud6wa_display.cpp#L124-L136) | A new guidance session can take over from a quiet CarPlay Advanced renderer. | Existing handoff behavior is useful evidence, not proof of safe ownership in all transitions. |

Positive evidence: [CPA issue #22](https://github.com/st1ng/nbtevo-carplay-advanced/issues/22)
reports a working F30/6WA with both extensions, but it is ID5 and not the target
F36 on these pinned builds. Conversely [AA issue #347](https://github.com/Sq00ky/Supra-iDrive6-Android-Auto/issues/347)
documents a similar ID6/6WA HUD configuration that failed to display arrows even
when tested independently. [AA issue #446](https://github.com/Sq00ky/Supra-iDrive6-Android-Auto/issues/446)
describes overlapping guidance/warnings in another F-series 6WA vehicle.

The community [clusterhud-service](https://github.com/st1ng/clusterhud-service)
is an especially relevant candidate: one process arbitrates HUD access. Its
README at commit `8612291355d261c68046d39f2ff68f2c89c2790c` explicitly says it has
not been released or tested on a head unit and that app adapters are missing.
Do not deploy it from source to a car at this stage.

## Read-only preflight (first deliverable)

`tools/coexistence_preflight.py` uses the operating system's OpenSSH client and
Python 3.10+ standard library. Run only on a parked vehicle, using an already
working SSH connection and a previously verified host key. It uses no default
password, cannot unlock SSH, never copies firmware or reads credentials, and
does not upload a shell script. It checks QNX/OMAP identity, the HMI version,
presence of the two plugin/binary layouts, HUD flags and selected RAM markers.
The report does not include raw boot logs, Wi-Fi configuration contents, SSH
host, VIN or private addresses. No hardware functionality is inferred from
file existence. Environment-file overrides are deliberately not parsed.

From the repository folder:

```sh
python3 tools/coexistence_preflight.py --host YOUR_EXISTING_SSH_HOST --port 22
```

Use the real existing SSH port if it differs; for a local SSH forward, use
its already-configured local host and port. The script keeps strict host-key
checking enabled and stops if identity, authentication or an inventory marker
cannot be verified. Do not disable SSH host-key checking to make it work.

Alternatively, record the exact NBTevo release in iDrive/E-Sys and confirm
working CarPlay, the existing SSH status, installed apps, and the 6WA/HUD
factory navigation baseline manually. Redact personal data from logs before
sharing; do not commit vehicle diagnostics to this public fork.

Host tests (no SSH or vehicle needed):

```sh
python3 -m unittest discover -s tools -p 'test_coexistence_preflight.py' -v
```

## Implementation and acceptance gates

1. Establish exact firmware/HMI and present package state; retain an offline,
   verified backup and independently known recovery procedure. No firewall
   weakening, boot-script modification or coding change is part of preflight.
2. Verify each package separately on the exact head unit before attempting any
   dual installation. Test on a bench or in a stationary parked vehicle;
   the unmodified BMW navigation, camera/PDC, notifications and warnings must
   remain functional. Do not experiment while driving.
3. Implement and host-test a single-owner runtime contract for the two
   packages, preferably via the shared service once compatible adapters and
   hardware validation exist. Include explicit owner release, asynchronous
   cleanup ownership, crash recovery, unknown state fail-closed, and BMW
   route/warning preemption. AA idle media and clock writes are included;
   disable nonessential overlays for the initial validated configuration.
4. On a development bench, replay both session start orders, transitions with
   no route and with an active route, lost phone connection, daemon/process
   death, delayed cleanup, reconnect, sleep/wake, and interrupted install or
   removal. Assert an old owner cannot clear the new owner's guidance, and
   native BMW warnings are never hidden by a competing renderer.
5. Only after these tests, add release-specific installer compatibility,
   retaining conservative defaults, checksum validation, explicit consent,
   isolated backups, rollback, and protection for other HU variants. No
   relaxation of the installer refuses occurs in the present branch.

The first parked-car check is just data collection. Stop testing immediately
if guidance is wrong, duplicated, stale, warnings stop appearing, camera/PDC
malfunctions, or the head unit exhibits instability.
