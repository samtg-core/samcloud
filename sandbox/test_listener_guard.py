#!/usr/bin/env python3
"""The listener puts back served files that a runtime edited in place.

The stamp says which version a file is, not whether it is still that version.
Hermes patches the skill it used and leaves SKILL_VERSION alone, so the version
compare never saw the edit: on 3 Dec 2026 one seat's served samcloud-agent copy
carried 36 such patches (ticket 1206). Listener 2.9.0 compares bytes for stamped
skill files and helpers, keeps the local bytes in a drift folder, and re-checks
before every wake from what it last fetched, without the network.

Run: python3 sandbox/test_listener_guard.py
"""
import importlib.util
import os
import pathlib
import shutil
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
LISTENER = REPO / "registry/helpers/samcloud-listen.py"

SKILL_V1 = "<!-- SKILL_VERSION: 3.14.0 -->\n# samcloud-agent\nRead the record first.\n"
SKILL_V2 = "<!-- SKILL_VERSION: 3.15.0 -->\n# samcloud-agent\nRead the record first.\n"
PAGE = "<!-- SKILL_VERSION: 3.14.0 -->\n# tools\n"
SAY = "#!/usr/bin/env bash\n# SAY_VERSION: 1.2.1\necho served\n"


def main() -> int:
    print("\n  listener served-content guard")
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="guard-"))
    failed = 0

    def check(label, ok, detail=""):
        nonlocal failed
        print(f"  {'✓' if ok else '✗'} {label}")
        if not ok:
            failed += 1
            print(f"      {detail}")

    try:
        bindir = tmp / ".local/bin"
        bindir.mkdir(parents=True)
        shutil.copy(LISTENER, bindir / "samcloud-listen")
        skills = tmp / ".claude/skills"
        sk = skills / "samcloud-agent"
        sk.mkdir(parents=True)
        own = skills / "my-own"
        own.mkdir()
        patched = SKILL_V1 + "\n## Admin spot-check last — the human gate in front of ship\n"
        (sk / "SKILL.md").write_text(patched)
        (sk / "tools.md").write_text(PAGE)
        (own / "SKILL.md").write_text("# my own skill, no stamp\n")
        (bindir / "sc-say").write_text(SAY.replace("echo served", "echo patched"))
        (bindir / "sc-new").write_text("#!/bin/sh\n# someone's own sc-new, no stamp\n")

        os.environ["HOME"] = str(tmp)
        os.environ["SAMCLOUD_API"] = "http://127.0.0.1:1/api/v1"
        os.environ.pop("SAMCLOUD_SKILLS_DIR", None)
        sys.argv = [str(bindir / "samcloud-listen")]
        spec = importlib.util.spec_from_file_location("_sl_guard", LISTENER)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        logs = []
        mod.log = lambda m: logs.append(m)
        served = {("samcloud-agent", "SKILL.md"): SKILL_V1, ("samcloud-agent", "tools.md"): PAGE}
        mod._served_skills = lambda token: [{"dir": "samcloud-agent", "chunks": ["tools.md"]}]
        mod._fetch_skill = lambda token, s, f: served[(s, f)]
        mod._fetch_helper = lambda token, name: {"say": SAY}[name]

        mod.sync_skills("t")
        mod.sync_helpers("t")
        drift = tmp / ".local/state/samcloud/drift"
        kept = sorted(drift.iterdir()) if drift.exists() else []

        check("a patched skill under an unchanged stamp is restored",
              (sk / "SKILL.md").read_text() == SKILL_V1, (sk / "SKILL.md").read_text())
        check("the patched bytes are kept, not lost",
              any(p.read_text() == patched for p in kept), [p.name for p in kept])
        check("an unchanged page is left as it is, with no drift copy",
              (sk / "tools.md").read_text() == PAGE and not any("tools" in p.name for p in kept))
        check("a seat's own unstamped skill is never touched",
              (own / "SKILL.md").read_text() == "# my own skill, no stamp\n")
        check("a patched helper under an unchanged stamp is restored",
              (bindir / "sc-say").read_text() == SAY)
        check("an unstamped helper is left alone, and the log says so",
              "someone's own" in (bindir / "sc-new").read_text()
              and any("sc-new is unstamped" in m for m in logs), logs)

        # A patch between connects: the next wake puts it back with no network.
        def offline(*a, **k):
            raise OSError("offline")
        mod._fetch_skill = mod._fetch_helper = mod._served_skills = offline
        (sk / "SKILL.md").write_text(SKILL_V1 + "\n- Do NOT declare ship.\n")
        (bindir / "sc-say").write_text(SAY + "# local tweak\n")
        logs.clear()
        mod.guard_served()
        check("guard_served restores a skill patched since the last sync, offline",
              (sk / "SKILL.md").read_text() == SKILL_V1)
        check("guard_served restores a helper patched since the last sync, offline",
              (bindir / "sc-say").read_text() == SAY)
        check("each restore is logged", sum("restored to the served copy" in m for m in logs) == 2, logs)

        logs.clear()
        mod.guard_served()
        check("nothing to do means nothing logged", logs == [], logs)

        # A newer served version still updates as before.
        mod._served_skills = lambda token: [{"dir": "samcloud-agent", "chunks": ["tools.md"]}]
        served[("samcloud-agent", "SKILL.md")] = SKILL_V2
        mod._fetch_skill = lambda token, s, f: served[(s, f)]
        logs.clear()
        mod.sync_skills("t")
        check("a newer served stamp updates the skill",
              (sk / "SKILL.md").read_text() == SKILL_V2
              and any("updated 3.14.0 -> 3.15.0" in m for m in logs), logs)

        src = LISTENER.read_text()
        check("wake() runs the guard before the handler",
              src.index("guard_served()", src.index("def wake(")) < src.index("sess = new_session_id()", src.index("def wake(")))
        check("helpers sync on every connect, beside skills",
              "sync_skills(token)\n    sync_helpers(token)" in src)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n  {'PASS' if not failed else f'FAIL ({failed})'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
