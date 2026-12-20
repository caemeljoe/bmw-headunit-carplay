"""Host-only tests. No connection to a head unit is made."""

import shlex
import subprocess
import unittest
from unittest.mock import patch

import coexistence_preflight as cp


def encoded(values):
    return "\n".join(f"{cp.PREFIX}{key}={int(val) if isinstance(val, bool) else val}"
                     for key, val in values.items())


class PreflightTests(unittest.TestCase):
    def detection(self, **updates):
        return dict(system="QNX", node="hu-omap.nbt", hmi_local=True,
                    hmi_omap=False) | updates

    def observations(self, **updates):
        return dict.fromkeys(cp.PROBES, False) | dict(
            system="QNX", node="hu-omap.nbt", hmi_present=True,
            hmi_version="NBTevo_ID5_1903_Release", carplay_library=True,
            carplay_wifi_config_exists=True) | updates

    def test_select_node(self):
        self.assertFalse(cp.on_other_node(self.detection()))
        self.assertTrue(cp.on_other_node(self.detection(node="hu-jacinto.nbt", hmi_local=False, hmi_omap=True)))
        for kwargs in (dict(system="Linux"), dict(node="hu-intel.nbt"), dict(hmi_local=False),
                       dict(node="hu-jacinto.nbt", hmi_omap=False)):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                cp.on_other_node(self.detection(**kwargs))

    def test_decode_complete_and_ignore_banner(self):
        values = self.detection()
        self.assertEqual(cp.parse("private banner\n" + encoded(values), cp.DETECTION, ("system", "node")), values)

    def test_missing_duplicate_and_bad_markers_fail_closed(self):
        data = encoded(self.detection())
        for bad in (data.rsplit("\n", 1)[0], data + "\nCOEX1_node=hu-omap",
                    data.replace("hmi_local=1", "hmi_local=maybe"),
                    data + "\nCOEX1_other=1", data.replace("QNX", "QNX;reboot")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                cp.parse(bad, cp.DETECTION, ("system", "node"))

    def test_healthy_baseline_never_marks_coexistence_validated(self):
        self.assertEqual(cp.report(self.observations())["coexistence_status"], "unvalidated")

    def test_flags_and_multiple_daemons_report_risk(self):
        report = cp.report(self.observations(cpa_plugin_dir=True, cpa_hud_guidance_flag=True,
                           aa_hand_daemon=True, aa_package_daemon=True,
                           aa_package_env_exists=True, aa_package_media_flag=True))
        self.assertEqual(report["coexistence_status"], "unvalidated")
        for phrase in ("Both packages", "Both manual", "concurrent writers", "overrides"):
            self.assertTrue(any(phrase in note for note in report["notes"]))

    def test_unknown_omap_rejected(self):
        for kwargs in (dict(hmi_version=""), dict(hmi_present=False), dict(node="hu-jacinto.nbt")):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                cp.report(self.observations(**kwargs))

    def test_command_syntax_and_no_write_primitives(self):
        for command in (cp.detection_command(), cp.inventory_command(False), cp.inventory_command(True)):
            argv = shlex.split(command)
            script = argv[-1]
            subprocess.run(["sh", "-n", "-c", script], check=True)
            for forbidden in ("rm ", "mv ", "cp ", "mkdir ", "slay ", "reboot", "mount ", "touch ", "kill ", "--pf-install"):
                self.assertNotIn(forbidden, script)
            self.assertNotIn("cat /var/opt/conn", script)
            self.assertNotIn("cat /opt/aa/nbt-aad.env", script)

    def test_ssh_arguments_are_restricted(self):
        command = cp.ssh_command("169.254.199.99", 22, cp.detection_command())
        self.assertIn("StrictHostKeyChecking=yes", command)
        self.assertIn("ClearAllForwardings=yes", command)
        self.assertIn("root@169.254.199.99", command)
        for host in ("-oProxyCommand=bad", "root@example.com", "host;reboot", ""):
            with self.subTest(host=host), self.assertRaises(ValueError):
                cp.ssh_command(host, 22, "test")
        with self.assertRaises(ValueError):
            cp.ssh_command("localhost", 0, "test")

    def test_collect_uses_only_two_read_probes(self):
        detection = self.detection(node="hu-jacinto.nbt", hmi_omap=True, hmi_local=False)
        with patch.object(cp, "run_ssh", side_effect=[encoded(detection), encoded(self.observations())]) as ssh:
            report = cp.collect("localhost", 6969)
        self.assertEqual(ssh.call_count, 2)
        self.assertTrue(ssh.call_args.args[-1].startswith("on -f hu-omap "))
        self.assertEqual(report["coexistence_status"], "unvalidated")

    def test_failed_detection_never_probes_second_node(self):
        with patch.object(cp, "run_ssh", return_value=encoded(self.detection(system="Linux"))) as ssh:
            with self.assertRaises(ValueError):
                cp.collect("localhost", 22)
        self.assertEqual(ssh.call_count, 1)


if __name__ == "__main__":
    unittest.main()
