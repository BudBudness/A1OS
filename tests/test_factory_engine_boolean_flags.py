"""Regression coverage for the lightweight Factory engine wrappers."""

import runpy
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
FACTORY_ROOT = REPOSITORY_ROOT / "tools" / "a1os_factory"
ENGINE_IMPORT = "from tools.a1os_factory.engine_runtime import cli, make_engine"


def test_lightweight_factory_engine_approval_flags_are_booleans():
    engine_paths = sorted(
        path
        for path in FACTORY_ROOT.rglob("*_engine.py")
        if ENGINE_IMPORT in path.read_text(encoding="utf-8")
    )

    assert engine_paths, "expected lightweight Factory engine wrappers"

    for path in engine_paths:
        module_globals = runpy.run_path(str(path), run_name="a1os_factory_validation")
        engine = module_globals.get("ENGINE")

        assert engine is not None, f"{path.relative_to(REPOSITORY_ROOT)} did not define ENGINE"
        assert isinstance(engine.spec.requires_approval, bool), (
            f"{path.relative_to(REPOSITORY_ROOT)} has a non-boolean approval flag"
        )
