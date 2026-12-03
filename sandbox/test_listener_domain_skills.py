#!/usr/bin/env python3
"""A seat's domain skill is served from its page on the plane (listener 2.10.0).

A Hermes seat's own working skill (`producing`, `obelisk-tools`, ...) has no
SKILL_VERSION stamp, so the served-content guard never covered it and the
runtime patched it freely. wake.env now names a page per skill; the page body is
SKILL.md and each child page titled <name>.md is that file beside it. A page
revision replaces a file still equal to what was last served; any other local
difference is drift, kept and put back, here and by guard_served before a wake.
Task 1798.

Run: python3 sandbox/test_listener_domain_skills.py
"""
import importlib.util
import os
import pathlib
import shutil
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
LISTENER = REPO / "registry/helpers/samcloud-listen.py"

SKILL_R1 = "---\nname: obelisk-tools\n---\n# obelisk-tools\nGrow this skill on its page."
SKILL_R2 = SKILL_R1 + "\nNew: name the page you grow."
MEDIA = "# media\nRender on Obelisk."


def main() -> int:
    print("\n  listener domain skills from pages")
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="domain-"))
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
        skills = tmp / ".hermes/profiles/rail/skills"
        skills.mkdir(parents=True)
        own = skills / "notes-of-my-own"
        own.mkdir()
        (own / "SKILL.md").write_text("# the seat's own skill\n")

        os.environ["HOME"] = str(tmp)
        os.environ["SAMCLOUD_API"] = "http://127.0.0.1:1/api/v1"
        sys.argv = [str(bindir / "samcloud-listen")]
        spec = importlib.util.spec_from_file_location("_sl_domain", LISTENER)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        logs = []
        mod.log = lambda m: logs.append(m)

        # The plane: page 1108 with two children, one of them retired.
        docs = {
            1108: {"body": SKILL_R1, "children": [
                {"id": 1111, "title": "media.md", "status": "active"},
                {"id": 1199, "title": "old.md", "status": "archived"},
                {"id": 1200, "title": "../escape.md", "status": "active"}]},
            1111: {"body": MEDIA},
        }
        fetched = []

        def fetch(token, doc_id):
            fetched.append(doc_id)
            return docs[doc_id]
        mod._fetch_doc = fetch
        mod.DOMAIN_SKILLS = "obelisk-tools=doc:1108 bad-entry"
        mod.DOMAIN_SKILLS_DIR = str(skills)
        sk = skills / "obelisk-tools"

        mod.sync_domain_skills("t")
        check("a missing skill is installed from its page, with a final newline",
              (sk / "SKILL.md").read_text() == SKILL_R1 + "\n", (sk / "SKILL.md").read_text()[-40:])
        check("an active child page is the file beside it",
              (sk / "media.md").read_text() == MEDIA + "\n")
        check("a retired child or an unsafe title is never written",
              not (sk / "old.md").exists() and not (skills / "escape.md").exists()
              and 1199 not in fetched and 1200 not in fetched, fetched)
        check("a malformed wake.env entry is logged, not fatal",
              any("bad-entry" in m and "ignored" in m for m in logs), logs)
        check("a skill no page names is left alone",
              (own / "SKILL.md").read_text() == "# the seat's own skill\n")

        # A page revision reaches a file still equal to what was last served.
        docs[1108]["body"] = SKILL_R2
        logs.clear()
        mod.sync_domain_skills("t")
        check("a page revision updates the installed skill",
              (sk / "SKILL.md").read_text() == SKILL_R2 + "\n"
              and any("obelisk-tools/SKILL.md updated from doc 1108" in m for m in logs), logs)

        # The runtime patches the skill: the page wins, the patch is kept.
        patched = SKILL_R2 + "\n- runtime patch: always do X\n"
        (sk / "SKILL.md").write_text(patched)
        mod.sync_domain_skills("t")
        drift = tmp / ".local/state/samcloud/drift"
        kept = sorted(drift.iterdir()) if drift.exists() else []
        check("a runtime patch is put back to the page",
              (sk / "SKILL.md").read_text() == SKILL_R2 + "\n")
        check("the patched bytes are kept in the drift folder",
              any(p.read_text() == patched for p in kept), [p.name for p in kept])

        # Between connects, offline: the guard restores from what was last served.
        def offline(*a, **k):
            raise OSError("offline")
        mod._fetch_doc = offline
        (sk / "media.md").write_text(MEDIA + "\nlocal tweak\n")
        logs.clear()
        mod.guard_served()
        check("guard_served puts a domain skill file back before a wake, offline",
              (sk / "media.md").read_text() == MEDIA + "\n", logs)

        # A fetch failure keeps the installed copy as it is.
        logs.clear()
        mod.sync_domain_skills("t")
        check("a page that can't be read leaves the skill as it is",
              (sk / "SKILL.md").read_text() == SKILL_R2 + "\n"
              and any("fetch failed" in m and "kept as is" in m for m in logs), logs)

        # Not configured: nothing happens; half-configured: logged and skipped.
        mod.DOMAIN_SKILLS = ""
        logs.clear()
        mod.sync_domain_skills("t")
        check("no RAIL_DOMAIN_SKILLS means nothing is done", logs == [], logs)
        mod.DOMAIN_SKILLS, mod.DOMAIN_SKILLS_DIR = "obelisk-tools=doc:1108", ""
        mod.sync_domain_skills("t")
        check("RAIL_DOMAIN_SKILLS without a directory is logged and skipped",
              any("without RAIL_DOMAIN_SKILLS_DIR" in m for m in logs), logs)

        src = LISTENER.read_text()
        check("domain skills sync on every connect, after skills and helpers",
              "sync_skills(token)\n    sync_helpers(token)\n    sync_domain_skills(token)" in src)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n  {'PASS' if not failed else f'FAIL ({failed})'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
