"""Locate matching PostgreSQL tools without shell commands or platform-only paths."""
import os
import re
import shutil
import subprocess
from pathlib import Path


def postgres_clients(server_version, bin_dir=None, windows=None):
    major = server_version // 10000
    if major < 10:
        raise RuntimeError('This recovery workflow requires PostgreSQL 10 or later.')
    windows = os.name == 'nt' if windows is None else windows
    names = ('pg_dump', 'pg_restore')
    suffix = '.exe' if windows else ''
    if bin_dir:
        directory = Path(bin_dir)
        if not directory.is_absolute():
            raise RuntimeError('PG_BIN_DIR must be an absolute PostgreSQL client directory.')
        paths = {name: directory / (name + suffix) for name in names}
    else:
        found = {name: shutil.which(name + suffix) for name in names}
        if not any(found.values()) and windows:
            directory = Path(os.environ.get('ProgramFiles', r'C:\Program Files')) / 'PostgreSQL' / str(major) / 'bin'
            paths = {name: directory / (name + suffix) for name in names}
        elif all(found.values()):
            paths = {name: Path(found[name]) for name in names}
        else:
            raise RuntimeError('Install matching pg_dump and pg_restore clients on PATH, or set PG_BIN_DIR explicitly.')
    for name, path in paths.items():
        if not path.is_absolute() or not path.is_file():
            raise RuntimeError('PostgreSQL client files are missing. Check PATH or PG_BIN_DIR; no fallback from an explicit directory is attempted.')
        try:
            # Preserve the executable basename: Debian/Ubuntu pg_wrapper symlinks
            # select their operation from argv[0]. Do not resolve those symlinks.
            result = subprocess.run([str(path), '--version'], capture_output=True, text=True,
                                    check=True, timeout=15)
        except (OSError, subprocess.SubprocessError):
            raise RuntimeError('Cannot validate PostgreSQL client version. Check the installed client tools.') from None
        match = re.match(r'^' + name + r' \(PostgreSQL\) (\d+)(?:\.\d+)*\b', result.stdout.strip())
        if not match or int(match.group(1)) != major:
            raise RuntimeError('Recovery requires pg_dump and pg_restore matching the server major version. Set PG_BIN_DIR to the matching installation.')
    return paths
