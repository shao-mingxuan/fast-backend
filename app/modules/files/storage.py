"""Local disk safety and request-scoped compensation (single-instance lock required)."""
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
import os
import stat
from uuid import uuid4

from fastapi import HTTPException, Request
from app.common.db import db

def safe_path(directory: Path, name: str) -> Path:
    """Reject traversal and symlinks, including unsafe historic metadata."""
    if not name or name in {".", ".."} or "/" in name or "\\" in name or "\x00" in name:
        raise HTTPException(400, "非法文件路径")
    root = directory.resolve()
    path = root / name
    if path.is_symlink():
        raise HTTPException(400, "不允许符号链接文件")
    if path.parent != root:
        raise HTTPException(400, "非法文件路径")
    return path


def real_file(directory: Path, name: str) -> bool:
    try:
        path = safe_path(directory, name)
        return stat.S_ISREG(path.lstat().st_mode)
    except (HTTPException, OSError):
        return False


def move_no_replace(source: Path, destination: Path) -> None:
    """Same-filesystem publication: never overwrite an untracked disk file."""
    os.link(source, destination, follow_symlinks=False)
    try:
        source.unlink()
    except BaseException:
        destination.unlink(missing_ok=True)
        raise


def register(request: Request, kind: str, action) -> None:
    actions = getattr(request.state, kind, None)
    if actions is None:
        actions = []
        setattr(request.state, kind, actions)
    done = False

    def once():
        nonlocal done
        if not done:
            action()
            done = True

    actions.append(once)


def backup_file(request: Request, path: Path) -> None:
    """Deletion is reversible until persistence flush succeeds."""
    backup = path.parent / f".resource-{uuid4().hex}"
    move_no_replace(path, backup)
    register(request, "rollback_actions", lambda: move_no_replace(backup, path))
    register(request, "commit_actions", lambda: backup.unlink(missing_ok=True))

@contextmanager
def mutation(request: Request):
    """Route-level atomicity also works without the application middleware."""
    snapshot = deepcopy(db.__dict__)
    for kind in ("rollback_actions", "commit_actions"):
        if not hasattr(request.state, kind):
            setattr(request.state, kind, [])
    rollback_start = len(request.state.rollback_actions)
    commit_start = len(request.state.commit_actions)
    try:
        yield
    except BaseException as exc:
        cleanup_error = None
        for action in reversed(request.state.rollback_actions[rollback_start:]):
            try:
                action()
            except Exception as error:
                cleanup_error = error
        db.__dict__.clear()
        db.__dict__.update(snapshot)
        del request.state.commit_actions[commit_start:]
        # Keep idempotent rollback callbacks for the outer persistence boundary.
        if cleanup_error is not None:
            raise HTTPException(503, "磁盘补偿失败，请检查存储") from cleanup_error
        if isinstance(exc, OSError):
            raise HTTPException(503, "文件存储暂不可用") from exc
        raise
