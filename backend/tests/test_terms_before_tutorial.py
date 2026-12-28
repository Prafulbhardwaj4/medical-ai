"""The tutorial waits until the Terms of Service and Privacy Policy are accepted."""
import shutil
import subprocess
from pathlib import Path

import pytest

TUTORIAL = Path(__file__).resolve().parents[2] / "frontend" / "js" / "tutorial.js"

# Runs tutorial.js with a fake page: nothing may be asked for or drawn until acceptance.
SCRIPT = r"""
const calls = []; let accept;
global.window = { innerWidth: 1200, addEventListener() {}, Legal: { whenAccepted: () => new Promise(r => accept = r) } };
global.document = { addEventListener() {}, getElementById: () => null, querySelector: () => null };
global.api = async (method, url) => { calls.push(url); return url.includes('status') ? { completed: true } : []; };
require(process.argv[1]);
(async () => {
  const init = window.initTutorial || initTutorial, start = window.startTutorial || startTutorial;
  init('staff', 'receptionist', 'receptionist-home'); start('staff', 'nurse', 'nurse-home', false);
  await new Promise(r => setTimeout(r, 50));
  const before = calls.length;
  accept();
  await new Promise(r => setTimeout(r, 50));
  console.log(before, calls.length > 0);
})();
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_tutorial_waits_for_acceptance():
    out = subprocess.run(["node", "-e", SCRIPT, str(TUTORIAL)], capture_output=True, text=True, timeout=30)
    assert out.stdout.split() == ["0", "true"], out.stderr