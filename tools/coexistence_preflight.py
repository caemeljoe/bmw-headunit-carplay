#!/usr/bin/env python3
"""Read-only NBT Evo inventory for the experimental ID6 coexistence work.

No upload, install, reboot, coding, or configuration change is performed on
the head unit. Requires an existing SSH connection and a verified host key.
File existence is an observation, not proof of an active session or safety.
"""

import argparse
import json
import re
import shlex
import subprocess
import sys


PREFIX = "COEX1_"
HMI = "/opt/hmi/ID5"
CPA_PLUGIN = "/var/opt/hmi/data/rw/Plugins/CarPlayMenu"
CPA_DATA = "/var/opt/hmi/data/rw/carplaymenu"
AA_PLUGIN = "/opt/hmi/ID5/data/ro/Plugins/NbtAad"
AA_HAND = "/opt/aa"
AA_HAND_DATA = "/var/opt/aa"
AA_PACKAGE = "/var/opt/nbtapp/apps/com.github.sq00ky.android-auto"
AA_PACKAGE_DATA = "/var/opt/nbtapp/data/com.github.sq00ky.android-auto"


def shell(script):
    return "/bin/ksh -c " + shlex.quote(script)


def marker(key, expression):
    # expression is a fixed, internal shell predicate; never a user value.
    return f"if {expression}; then echo {PREFIX}{key}=1; else echo {PREFIX}{key}=0; fi"


def exists(path, kind="e"):
    return f"[ -{kind} {shlex.quote(path)} ]"


def any_exists(*paths):
    return " || ".join(exists(path) for path in paths)


def aa_flag(name, packaged):
    dirs = (AA_PACKAGE, AA_PACKAGE_DATA) if packaged else (AA_HAND, AA_HAND_DATA)
    return any_exists(*(f"{directory}/{name}" for directory in dirs))


DETECTION = {
    "hmi_local": exists(HMI, "d"),
    "hmi_omap": exists("/net/hu-omap/fs/sda0" + HMI, "d"),
}
PROBES = {
    "hmi_present": exists(HMI, "d"),
    "carplay_library": exists("/opt/conn/lib/carplay/devctrl/libconn_carplay.so", "f"),
    "carplay_wifi_config_exists": "ls /var/opt/conn/carplay/*.cfg >/dev/null 2>&1",
    "cpa_plugin_dir": exists(CPA_PLUGIN, "d"),
    "cpa_manifest": exists(f"{CPA_PLUGIN}/CarPlayMenu.manifest", "f"),
    "cpa_hud_only": exists(f"{CPA_PLUGIN}/hud_only", "f"),
    "cpa_hud_guidance_flag": exists(f"{CPA_DATA}/hud_guidance", "f"),
    "cpa_safe_mode": exists(f"{CPA_DATA}/safe_mode", "f"),
    "cpa_route_marker": exists("/dev/shmem/carplaymenu-routeguidance"),
    "aa_plugin_dir": exists(AA_PLUGIN, "d"),
    "aa_manifest": exists(f"{AA_PLUGIN}/NbtAad.manifest", "f"),
    "aa_hand_daemon": exists(f"{AA_HAND}/nbt-aad", "f"),
    "aa_package_daemon": exists(f"{AA_PACKAGE}/nbt-aad", "f"),
    "aa_hand_env_exists": exists(f"{AA_HAND}/nbt-aad.env", "f"),
    "aa_package_env_exists": exists(f"{AA_PACKAGE_DATA}/nbt-aad.env", "f"),
    "aa_hand_firewall_backup": exists(f"{AA_HAND}/pf.bak", "f"),
    "aa_package_firewall_backup": exists(f"{AA_PACKAGE_DATA}/pf.bak", "f"),
    "aa_hand_nav_flag": aa_flag("kombi-nav", False),
    "aa_hand_media_flag": aa_flag("kombi-media", False),
    "aa_hand_clock_flag": aa_flag("kombi-clock", False),
    "aa_package_nav_flag": aa_flag("kombi-nav", True),
    "aa_package_media_flag": aa_flag("kombi-media", True),
    "aa_package_clock_flag": aa_flag("kombi-clock", True),
    "aa_shown_marker": exists("/dev/shmem/nbt-aad-kombi-nav.shown"),
}


def detection_command():
    return shell("; ".join([
        f'echo "{PREFIX}system=$(uname -s)"',
        f'echo "{PREFIX}node=$(uname -n)"',
        *(marker(key, predicate) for key, predicate in DETECTION.items()),
    ]))


def inventory_command(on_omap):
    script = "; ".join([
        f'echo "{PREFIX}system=$(uname -s)"',
        f'echo "{PREFIX}node=$(uname -n)"',
        f'echo "{PREFIX}hmi_version=$(head -n 1 {HMI}/data/ro/version.txt 2>/dev/null)"',
        *(marker(key, predicate) for key, predicate in PROBES.items()),
    ])
    return ("on -f hu-omap " if on_omap else "") + shell(script)


def parse(stdout, booleans, strings):
    """Strictly retain only known markers; never relay SSH banners or logs."""
    expected = set(booleans) | set(strings)
    values = {}
    for line in stdout.splitlines():
        if not line.startswith(PREFIX):
            continue
        key, sep, value = line[len(PREFIX):].partition("=")
        if not sep or key not in expected or key in values:
            raise ValueError("Unexpected or duplicate inventory marker")
        if key in booleans:
            if value not in ("0", "1"):
                raise ValueError("Invalid presence marker")
            values[key] = value == "1"
        else:
            if not re.fullmatch(r"[A-Za-z0-9._ -]{0,120}", value):
                raise ValueError("Unexpected inventory text")
            values[key] = value
    if values.keys() != expected:
        raise ValueError("Incomplete inventory; do not infer missing markers as absent")
    return values


def on_other_node(detection):
    node = detection["node"].split(".", 1)[0]
    if detection["system"] != "QNX":
        raise ValueError("Not a supported QNX head unit")
    if node == "hu-omap" and detection["hmi_local"]:
        return False
    if node == "hu-jacinto" and detection["hmi_omap"]:
        return True
    raise ValueError("Cannot identify NBT Evo OMAP; wait for iDrive to start")


def report(observations):
    if (observations["system"] != "QNX"
            or observations["node"].split(".", 1)[0] != "hu-omap"
            or not observations["hmi_present"]
            or not observations["hmi_version"]):
        raise ValueError("Incomplete or unexpected OMAP identity")
    cpa = observations["cpa_plugin_dir"] or observations["cpa_manifest"]
    aa = (observations["aa_plugin_dir"] or observations["aa_manifest"]
          or observations["aa_hand_daemon"] or observations["aa_package_daemon"])
    notes = []
    if cpa and aa:
        notes.append("Both packages or remnants detected; coexistence is not validated.")
    if observations["aa_hand_daemon"] and observations["aa_package_daemon"]:
        notes.append("Both manual and NBTApps Android Auto daemons detected; resolve ambiguity first.")
    if observations["cpa_hud_guidance_flag"] and any(
        observations[key] for key in PROBES if key.startswith("aa_") and key.endswith("_flag")
    ):
        notes.append("Both add-ons have HUD-related flags; potential concurrent writers.")
    if observations["aa_hand_env_exists"] or observations["aa_package_env_exists"]:
        notes.append("AA environment exists; its overrides are intentionally not read.")
    if not observations["carplay_library"]:
        notes.append("CarPlay software library not detected.")
    if not observations["carplay_wifi_config_exists"]:
        notes.append("CarPlay Wi-Fi configuration not detected.")
    return {
        "schema": 1,
        "target": "BMW NBT Evo / ID6 / 6WA (hardware and ID6 must be confirmed manually)",
        "observations": observations,
        "notes": notes,
        "coexistence_status": "unvalidated",
        "limitations": [
            "File presence is not runtime ownership or a version check.",
            "Wi-Fi configuration and firewall backup presence do not prove functionality or firewall state.",
            "No credentials, file contents (except HMI version), logs, VIN, or addresses are included.",
        ],
    }


def ssh_command(host, port, remote_command):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", host):
        raise ValueError("Use a plain IPv4 address or SSH hostname")
    if not 1 <= port <= 65535:
        raise ValueError("Invalid SSH port")
    return ["ssh", "-T", "-o", "StrictHostKeyChecking=yes", "-o", "ClearAllForwardings=yes",
            "-o", "ForwardAgent=no", "-o", "ForwardX11=no", "-o", "ConnectTimeout=10",
            "-p", str(port), f"root@{host}", remote_command]


def run_ssh(host, port, command):
    result = subprocess.run(ssh_command(host, port, command), stdin=None,
                            capture_output=True, text=True, timeout=60, check=False)
    if result.returncode:
        raise ValueError("Read-only SSH probe failed; check the existing SSH connection and trusted host key")
    return result.stdout


def collect(host, port):
    detection = parse(run_ssh(host, port, detection_command()), DETECTION, ("system", "node"))
    observations = parse(run_ssh(host, port, inventory_command(on_other_node(detection))),
                         PROBES, ("system", "node", "hmi_version"))
    return report(observations)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, help="Existing NBT Evo SSH hostname/IPv4 address")
    parser.add_argument("--port", type=int, default=22)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(collect(args.host, args.port), indent=2))
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        # Never output raw SSH errors or banners, which can include addresses.
        print("Preflight stopped: " + (str(exc) if isinstance(exc, ValueError) else "SSH unavailable or timed out"),
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
