"""A stand-in for `ssh` that runs the command here, as sshd would there.

The command gets a session of its own and a bare environment: a home
($STUB_FAR_HOME), a shell ($STUB_FAR_SHELL, default sh) and the PATH sshd gives.
So the far side's own profile has to supply everything else. The arguments go
to `ssh.json` in that home. $STUB_SSH_FAILS makes it fail as ssh itself does,
with that text and status 255.

On Windows there is no POSIX shell to act as the far side, so `claude` is run
directly there: what is tested is this side.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path


def main() -> int:
    home = Path(os.environ["STUB_FAR_HOME"])
    (home / "ssh.json").write_text(json.dumps(sys.argv[1:]), encoding="utf-8")
    if why := os.environ.get("STUB_SSH_FAILS"):
        print(why, file=sys.stderr)
        return 255
    command = sys.argv[-1]
    if os.name == "nt":
        far = shlex.split(shlex.split(command)[-1])
        arguments = far[far.index("sh", 4) + 4:]  # after the script: sh, program, directory, limit
        stub = Path(__file__).with_name("stub_claude.py")
        env = {**os.environ, "STUB_LOG": str(home / "stub.json")}
        return subprocess.run([sys.executable, "-I", str(stub), *arguments], env=env, check=False).returncode
    shell = os.environ.get("STUB_FAR_SHELL", "/bin/sh")
    os.setsid()
    os.execve(shell, [shell, "-c", command],
              {"HOME": str(home), "SHELL": shell, "PATH": "/usr/bin:/bin", "USER": "far"})


if __name__ == "__main__":
    sys.exit(main())
