"""Track newly written private documents until their request transaction commits."""
from contextvars import ContextVar
import logging,re
from django.core.files.storage import default_storage

pending_files=ContextVar('private_document_rollbacks',default=None)
logger=logging.getLogger(__name__)


def save_private_file(name,content):
    pending=pending_files.get()
    if pending is None:
        raise RuntimeError('Private file writes require a request rollback scope.')
    if not re.fullmatch(r'[a-z][a-z0-9_/]*/[0-9a-f]{32}\.(?:pdf|png)',name) or any(part in ['.','..',''] for part in name.split('/')):
        raise ValueError('Invalid generated private document path.')
    saved=default_storage.save(name,content)
    pending.append((default_storage,saved))
    return saved


def discard_private_files(files):
    for storage,name in reversed(files):
        try:storage.delete(name)
        except Exception:
            # Never mask the original transaction failure or log private paths.
            logger.error('A new private document could not be removed after rollback; administrator reconciliation is required.')
