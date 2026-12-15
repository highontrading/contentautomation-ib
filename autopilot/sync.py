"""Keep the posted log and post files on their own branch, autopilot-log, so runs never
touch main. pull: copy data/ and posts/ from that branch into the working tree.
push: commit the working tree's data/ and posts/ onto that branch and push it."""
import os
import shutil
import subprocess
import tempfile

from . import ROOT

BRANCH = os.environ.get("AUTOPILOT_LOG_BRANCH", "autopilot-log")
DIRS = ("data", "posts")


def _git(*a, cwd=ROOT, check=True):
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=check)


def _fetch():
    return _git("fetch", "-q", "origin", BRANCH, check=False).returncode == 0


def pull():
    if not _fetch():
        print(f"no {BRANCH} branch yet; starting with an empty log")
        return
    for d in DIRS:
        _git("checkout", "FETCH_HEAD", "--", d, check=False)
    _git("reset", "-q", "--", *DIRS, check=False)  # leave them unstaged on the current branch
    print(f"loaded {', '.join(DIRS)} from {BRANCH}")


def push(message):
    tmp = tempfile.mkdtemp(prefix="aplog-")
    try:
        if _fetch():
            _git("worktree", "add", "-q", "--detach", tmp, "FETCH_HEAD")
        else:
            _git("worktree", "add", "-q", "--detach", tmp, "HEAD")
            _git("checkout", "-q", "--orphan", "tmp-log", cwd=tmp)
            _git("rm", "-rqf", ".", cwd=tmp, check=False)
        for d in DIRS:
            src = os.path.join(ROOT, d)
            if os.path.isdir(src):
                shutil.copytree(src, os.path.join(tmp, d), dirs_exist_ok=True)
        _git("add", *DIRS, cwd=tmp)
        if _git("diff", "--cached", "--quiet", cwd=tmp, check=False).returncode == 0:
            print("log unchanged")
            return
        _git("-c", "user.name=ideabro-autopilot", "-c", "user.email=autopilot@users.noreply.github.com",
             "commit", "-qm", message, cwd=tmp)
        for attempt in range(4):
            r = _git("push", "-q", "origin", f"HEAD:refs/heads/{BRANCH}", cwd=tmp, check=False)
            if r.returncode == 0:
                print(f"log pushed to {BRANCH}")
                return
            # someone else pushed first: replay our commit on top of theirs
            _git("fetch", "-q", "origin", BRANCH, cwd=tmp, check=False)
            _git("rebase", "-q", "FETCH_HEAD", cwd=tmp, check=False)
        raise RuntimeError("could not push the log: " + r.stderr[-300:])
    finally:
        _git("worktree", "remove", "--force", tmp, check=False)
        shutil.rmtree(tmp, ignore_errors=True)
