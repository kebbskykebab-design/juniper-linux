#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise menu state changes using synthetic responses; never run the backend."""
from pathlib import Path
import subprocess
import unittest

MENU = Path(__file__).resolve().parents[1] / "scripts/installer-menu"


class MenuTests(unittest.TestCase):
    def run_menu(self, body):
        proc = subprocess.run(["bash", "-c", 'set -eu; source "$1";\n' + body,
                               "menu-test", str(MENU)], text=True, capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def test_profile_change_clears_previous_target(self):
        out = self.run_menu('''
menu_dialog() { printf xfce; }
profile=cli disk=/dev/synthetic confirmed_identity=1:2
menu_profile
printf '%s|%s|%s' "$profile" "$disk" "$confirmed_identity"
''')
        self.assertEqual(out, "xfce||")

    def test_profile_cancellation_preserves_selection(self):
        out = self.run_menu('''
menu_dialog() { return 1; }
profile=cli disk=/dev/synthetic confirmed_identity=1:2
menu_profile
printf '%s|%s|%s' "$profile" "$disk" "$confirmed_identity"
''')
        self.assertEqual(out, "cli|/dev/synthetic|1:2")

    def test_erase_dialog_cancel_propagates_failure(self):
        out = self.run_menu('''
menu_dialog() { return 1; }
menu_clear() { :; }
disk=/dev/synthetic answer=unset
if menu_confirm_erase 'ERASE /dev/synthetic'; then printf accepted; else printf cancelled; fi
''')
        self.assertEqual(out, "cancelled")


if __name__ == "__main__":
    unittest.main()
