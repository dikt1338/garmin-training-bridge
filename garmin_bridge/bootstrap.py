"""Repair only bridge-owned persistent files, then drop privileges before networking."""
import os
import stat
import sys
from pathlib import Path

UID = GID = 10001
FILES = ('imports.json', 'imports.tmp', 'app_state.json', 'app_state.tmp',
         'auth.json', 'auth.tmp')


def secure(path, directory=False):
    st = path.lstat()
    valid = stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode) and st.st_nlink == 1
    if not valid:
        raise RuntimeError('Unsafe persistent bridge path')
    os.chown(path, UID, GID, follow_symlinks=False)
    os.chmod(path, 0o700 if directory else 0o600)


def migrate(data):
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    secure(data, True)
    for name in FILES:
        path = data / name
        if path.exists() or path.is_symlink():
            secure(path)
    tokens = data / 'garmin_tokens'
    tokens.mkdir(mode=0o700, exist_ok=True)
    secure(tokens, True)
    for path in tokens.iterdir():
        secure(path)


if __name__ == '__main__':
    os.umask(0o077)
    if os.getuid() == 0:
        migrate(Path('/data'))
        os.setgroups([])
        os.setgid(GID)
        os.setuid(UID)
    if os.getuid() != UID or os.getgid() != GID:
        raise RuntimeError('Bridge must run as its dedicated unprivileged user')
    os.execvp(sys.argv[1], sys.argv[1:])
