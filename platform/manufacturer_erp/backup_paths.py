"""Prepare local backup storage without following directory redirects."""
from pathlib import Path


class BackupPathError(RuntimeError):
    pass


def private_backup_root(base):
    root=Path(base).resolve()
    directory=root/'backups'
    try:
        if directory.is_symlink() or directory.resolve()!=directory:
            raise BackupPathError('Backup storage must be a real project-local directory, not a symlink or junction.')
        directory.mkdir(mode=0o700,exist_ok=True)
        if not directory.is_dir() or directory.is_symlink() or directory.resolve()!=directory:
            raise BackupPathError('Backup storage must be a real project-local directory.')
    except OSError:
        raise BackupPathError('Cannot prepare private backup storage. Check the project directory and filesystem permissions.') from None
    return directory
