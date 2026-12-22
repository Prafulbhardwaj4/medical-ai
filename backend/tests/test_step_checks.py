"""The standalone step checks (plan gates and limits, seed data, Bill of Supply and GST switch, super admin API) run as tests."""
import os
import subprocess
import sys

import pytest

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


@pytest.mark.parametrize("script", ["check_plan_seed", "check_plan_gate", "check_gst_bills", "check_superadmin_hospitals"])
def test_step_check_passes(script):
    env = dict(os.environ, ENVIRONMENT="test")
    env.pop("DATABASE_URL", None)
    r = subprocess.run([sys.executable, os.path.join("scripts", f"{script}.py")], cwd=BACKEND, env=env,
                       capture_output=True, text=True, timeout=240)
    assert r.returncode == 0, (r.stdout + r.stderr)[-2000:]
    assert "OK" in r.stdout