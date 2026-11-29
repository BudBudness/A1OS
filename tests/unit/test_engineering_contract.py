"""CI-level acceptance test for the neutral engineering contract."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def test_canonical_engineering_contract_passes():
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/control-plane/check_engineering_contract.py"), "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "A1OS_ENGINEERING_CONTRACT=PASS" in result.stdout
