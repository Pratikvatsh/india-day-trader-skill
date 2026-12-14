#!/usr/bin/env python3
"""Install the India Day Trader skills into your AI agent. Standard library only.

    python install.py claude          # Claude Code          -> ~/.claude/skills
    python install.py codex           # OpenAI Codex         -> $CODEX_HOME/skills (default ~/.codex/skills)
    python install.py antigravity     # Google Antigravity   -> ~/.gemini/config/skills
    python install.py agents          # tools that read the shared ~/.agents/skills folder
    python install.py --dest DIR      # any other skills folder, e.g. a project's .agents/skills
    python install.py claude-ai       # zips in dist/ to upload at claude.ai (Customize > Skills)
    python install.py --list          # where each target lives and whether the skills are there

Add --dry-run to see what would happen without copying anything. Installing again
replaces the trader-* skill folders with this version; your own data lives in the
trader/ folder of your project, never inside a skill folder, so it is not touched.
"""

import argparse
import os
import re
import shutil
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store")


def targets():
    home = os.path.expanduser("~")
    return {
        "claude": os.path.join(home, ".claude", "skills"),
        "codex": os.path.join(os.environ.get("CODEX_HOME") or os.path.join(home, ".codex"), "skills"),
        "antigravity": os.path.join(home, ".gemini", "config", "skills"),
        "agents": os.path.join(home, ".agents", "skills"),
    }


def skills(root=HERE):
    """The skill folders shipped in this repository, sorted."""
    return sorted(d for d in os.listdir(root)
                  if d.startswith("trader-") and os.path.isfile(os.path.join(root, d, "SKILL.md")))


def install(dest, dry_run=False, root=HERE):
    names = skills(root)
    if not names:
        raise SystemExit("install.py: no trader-* skills found next to install.py")
    print("%s %d skills into %s" % ("Would install" if dry_run else "Installing", len(names), dest))
    for name in names:
        target = os.path.join(dest, name)
        action = "replace" if os.path.exists(target) else "add"
        print("  %-8s %s" % (action, name))
        if dry_run:
            continue
        os.makedirs(dest, exist_ok=True)
        if os.path.exists(target):
            shutil.rmtree(target)
        shutil.copytree(os.path.join(root, name), target, ignore=IGNORE)
    if not dry_run:
        print("Done. Start a new session in your agent so it picks up the skills.")
    return names


def short_description(skill_md):
    m = re.search(r'^\s+short-description:\s*"(.*)"\s*$', skill_md, re.M)
    if not m:
        raise SystemExit("install.py: no metadata.short-description in a SKILL.md")
    return m.group(1)


def claude_ai_skill_md(skill_md):
    """Claude.ai uploads take a description of at most 200 characters: swap in the short one."""
    short = short_description(skill_md)
    out, n = re.subn(r"^description: >-\n(?:  .*\n)+", 'description: "%s"\n' % short, skill_md, count=1, flags=re.M)
    if n != 1:
        raise SystemExit("install.py: could not find the description block")
    return out


def build_zips(out_dir, dry_run=False, root=HERE):
    """One zip per skill, the skill folder at the root of the zip, as claude.ai expects."""
    names = skills(root)
    print("%s %d zips in %s" % ("Would build" if dry_run else "Building", len(names), out_dir))
    if dry_run:
        return []
    os.makedirs(out_dir, exist_ok=True)
    made = []
    for name in names:
        path = os.path.join(out_dir, name + ".zip")
        src = os.path.join(root, name)
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for base, dirs, files in os.walk(src):
                dirs[:] = sorted(d for d in dirs if d != "__pycache__")
                for f in sorted(files):
                    if f.endswith(".pyc") or f == ".DS_Store":
                        continue
                    full = os.path.join(base, f)
                    arc = os.path.join(name, os.path.relpath(full, src)).replace(os.sep, "/")
                    if f == "SKILL.md" and base == src:
                        with open(full, encoding="utf-8") as fh:
                            z.writestr(arc, claude_ai_skill_md(fh.read().replace("\r\n", "\n")))
                    else:
                        z.write(full, arc)
        made.append(path)
        print("  built    %s" % os.path.basename(path))
    print("Upload them at claude.ai: Customize > Skills > Add > Upload skill. Upload trader-study"
          " together with trader-paper and trader-scanner, which use it.")
    return made


def show_list():
    names = skills()
    for key, path in targets().items():
        have = sum(os.path.isfile(os.path.join(path, n, "SKILL.md")) for n in names)
        print("  %-12s %-45s %d of %d skills installed" % (key, path, have, len(names)))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Install the India Day Trader skills into your AI agent.",
                                 epilog="Targets: claude, codex, antigravity, agents, claude-ai.")
    ap.add_argument("target", nargs="?", choices=sorted(targets()) + ["claude-ai"])
    ap.add_argument("--dest", help="install into this skills folder instead")
    ap.add_argument("--out", default=os.path.join(HERE, "dist"), help="where claude-ai zips go (dist/)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--list", action="store_true", help="show each target and what is installed there")
    a = ap.parse_args(argv)
    if a.list:
        return show_list()
    if a.target == "claude-ai":
        build_zips(a.out, a.dry_run)
        return 0
    if a.dest:
        install(os.path.abspath(os.path.expanduser(a.dest)), a.dry_run)
        return 0
    if not a.target:
        ap.print_help()
        print()
        return show_list()
    install(targets()[a.target], a.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
