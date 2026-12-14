"""install.py and the cross-agent skill format (Claude Code, Codex, Antigravity, claude.ai). Offline."""

import importlib.util
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout

from _load import ROOT

spec = importlib.util.spec_from_file_location("india_install", os.path.join(ROOT, "install.py"))
inst = importlib.util.module_from_spec(spec)
_dwb, sys.dont_write_bytecode = sys.dont_write_bytecode, True   # no __pycache__ in the repo root
spec.loader.exec_module(inst)
sys.dont_write_bytecode = _dwb

ALLOWED_KEYS = {"name", "description", "license", "allowed-tools", "metadata"}  # Agent Skills spec


def frontmatter(name):
    with open(os.path.join(ROOT, name, "SKILL.md"), encoding="utf-8") as fh:
        text = fh.read().replace("\r\n", "\n")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    fm = m.group(1)
    keys, cur, vals = {}, None, {}
    for line in fm.split("\n"):
        k = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if k:
            cur = k.group(1)
            keys[cur] = True
            vals[cur] = [] if k.group(2) in (">-", ">", "|", "|-", "") else [k.group(2).strip('"')]
        elif cur:
            vals[cur].append(line.strip())
    return keys, {k: " ".join(x for x in v if x) for k, v in vals.items()}, text


def quiet(fn, *args, **kw):
    with redirect_stdout(io.StringIO()):
        return fn(*args, **kw)


class SkillFormat(unittest.TestCase):
    """What Codex's validator, Antigravity and claude.ai uploads require."""

    def test_thirteen_skills(self):
        self.assertEqual(len(inst.skills()), 13)

    def test_frontmatter_is_portable(self):
        for name in inst.skills():
            keys, vals, text = frontmatter(name)
            self.assertLessEqual(set(keys), ALLOWED_KEYS, name)
            self.assertEqual(vals["name"], name, name)
            self.assertRegex(name, r"^[a-z0-9]+(-[a-z0-9]+)*$")
            desc = vals["description"]
            self.assertLessEqual(len(desc), 1024, "%s description is %d characters" % (name, len(desc)))
            self.assertNotRegex(desc, r"[<>]", name)
            short = inst.short_description(text)
            self.assertLessEqual(len(short), 200, "%s short-description is %d characters" % (name, len(short)))
            self.assertGreater(len(short), 40, name)
            self.assertNotRegex(short, r'[<>"]', name)

    def test_no_install_path_is_hard_coded(self):
        for name in inst.skills():
            _, _, text = frontmatter(name)
            self.assertNotIn("~/.claude/skills", text, name)
            if "${CLAUDE_SKILL_DIR}" in text:
                self.assertIn("is this skill's folder", text, name)   # explained for non-Claude agents
            self.assertIn("use `python` where a command says `python3`", text, name)


class Install(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_install_copies_every_skill_without_caches(self):
        dest = os.path.join(self.tmp, "skills")
        names = quiet(inst.install, dest)
        self.assertEqual(sorted(os.listdir(dest)), names)
        for n in names:
            self.assertTrue(os.path.isfile(os.path.join(dest, n, "SKILL.md")), n)
        for base, dirs, files in os.walk(dest):
            self.assertNotIn("__pycache__", dirs)
            self.assertFalse([f for f in files if f.endswith(".pyc")])

    def test_reinstall_replaces_and_keeps_other_skills(self):
        dest = os.path.join(self.tmp, "skills")
        os.makedirs(os.path.join(dest, "someone-elses-skill"))
        os.makedirs(os.path.join(dest, "trader-scanner"))
        with open(os.path.join(dest, "trader-scanner", "stale.txt"), "w") as fh:
            fh.write("old")
        quiet(inst.install, dest)
        self.assertTrue(os.path.isdir(os.path.join(dest, "someone-elses-skill")))
        self.assertFalse(os.path.exists(os.path.join(dest, "trader-scanner", "stale.txt")))

    def test_dry_run_writes_nothing(self):
        dest = os.path.join(self.tmp, "skills")
        quiet(inst.install, dest, dry_run=True)
        self.assertFalse(os.path.exists(dest))

    def test_targets(self):
        t = inst.targets()
        self.assertTrue(t["claude"].endswith(os.path.join(".claude", "skills")))
        self.assertTrue(t["antigravity"].endswith(os.path.join(".gemini", "config", "skills")))
        self.assertTrue(t["agents"].endswith(os.path.join(".agents", "skills")))
        old = os.environ.get("CODEX_HOME")
        os.environ["CODEX_HOME"] = os.path.join(self.tmp, "codex")
        try:
            self.assertEqual(inst.targets()["codex"], os.path.join(self.tmp, "codex", "skills"))
        finally:
            if old is None:
                os.environ.pop("CODEX_HOME")
            else:
                os.environ["CODEX_HOME"] = old

    def test_claude_ai_zips(self):
        made = quiet(inst.build_zips, self.tmp)
        self.assertEqual(len(made), 13)
        for path in made:
            name = os.path.basename(path)[:-4]
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
                self.assertIn(name + "/SKILL.md", names)
                self.assertTrue(all(n.startswith(name + "/") for n in names), name)   # folder at the root
                self.assertFalse([n for n in names if "__pycache__" in n or n.endswith(".pyc")])
                md = z.read(name + "/SKILL.md").decode("utf-8")
            desc = re.search(r'^description: "(.*)"$', md, re.M).group(1)
            self.assertLessEqual(len(desc), 200, name)
            self.assertIn("name: %s\n" % name, md)


class InstalledSkillsRun(unittest.TestCase):
    """The tools work from an installed copy, not only from the repository."""

    def test_tools_run_from_the_install_folder(self):
        tmp = tempfile.mkdtemp()
        try:
            dest = os.path.join(tmp, "skills")
            quiet(inst.install, dest)
            for skill, script in (("trader-scanner", "scan.py"), ("trader-study", "study.py"),
                                  ("trader-paper", "paper.py"), ("trader-exit", "exit.py")):
                r = subprocess.run([sys.executable, os.path.join(dest, skill, script), "--help"],
                                   cwd=tmp, capture_output=True, text=True, timeout=60)
                self.assertEqual(r.returncode, 0, "%s: %s" % (script, r.stderr[-400:]))
            # trader-paper finds trader-study as its sibling folder
            r = subprocess.run([sys.executable, os.path.join(dest, "trader-paper", "paper.py"), "check",
                                "--date", "2026-12-15"], cwd=tmp, capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("OK", r.stdout)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
