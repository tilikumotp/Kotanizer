"""Hash-verified, previewable and reversible filesystem operations."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import uuid
from pathlib import Path
from typing import Any

from loguru import logger

from app.database.repository import Repository
from app.models.api_schema import DiffTreeNode, DryRunDiffTree, PlanOperation


def _file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class TransactionManager:
    """Plans and executes safe move/rename operations and LIFO rollback."""

    def __init__(self, repository: Repository) -> None:
        self.repository = repository
        self._lock = threading.RLock()

    def create_dry_run_plan(
        self, root_folder: str | Path, operations: list[PlanOperation], operation_type: str = "organize"
    ) -> DryRunDiffTree:
        root = Path(root_folder).expanduser().resolve(strict=True)
        if not root.is_dir():
            raise ValueError(f"Transaction root is not a directory: {root}")
        normalized: list[PlanOperation] = []
        tree: dict[str, Any] = {}
        current_tree: dict[str, Any] = {}
        seen_sources: set[str] = set()
        seen_targets: set[str] = set()
        for operation in operations:
            source = Path(operation.original_path).expanduser().resolve(strict=True)
            target = Path(operation.new_path).expanduser().resolve(strict=False)
            self._assert_inside(root, source)
            self._assert_inside(root, target)
            if not source.is_file():
                raise ValueError(f"Transaction source is not a file: {source}")
            if source == target:
                raise ValueError(f"Source and destination are identical: {source}")
            # Windows/macOS file systems are case-insensitive, so compare case-folded
            if str(source).casefold() in seen_sources:
                raise ValueError(f"The same file is planned twice: {source}")
            if str(target).casefold() in seen_targets:
                raise ValueError(f"Two operations use the same destination: {target}")
            seen_sources.add(str(source).casefold())
            seen_targets.add(str(target).casefold())
            if target.exists():
                raise FileExistsError(f"Transaction destination already exists: {target}")
            if operation.op_type not in {"move", "rename"}:
                raise ValueError(f"Unsupported transaction operation: {operation.op_type}")
            actual_hash = _file_hash(source)
            if operation.file_hash and operation.file_hash != actual_hash:
                raise ValueError(f"Source changed since the plan was prepared: {source}")
            item = operation.model_copy(
                update={"original_path": str(source), "new_path": str(target), "file_hash": actual_hash}
            )
            normalized.append(item)
            node = tree
            relative = target.relative_to(root)
            for part in relative.parts:
                node = node.setdefault(part, {})
            node["__operation__"] = operation.model_dump()
            current_node = current_tree
            for part in source.relative_to(root).parts:
                current_node = current_node.setdefault(part, {})
            current_node["__operation__"] = {**operation.model_dump(), "op_type": "source"}
        batch_id = str(uuid.uuid4())
        created_dirs = sorted({
            str(parent)
            for operation in normalized
            for parent in operation_target_parents(operation, root)
            if not parent.exists()
        })
        summary = {
            "count": len(normalized),
            "created_directories": [],
            "planned_directories": created_dirs,
        }
        self.repository.create_batch(batch_id, str(root), operation_type, summary)
        try:
            for operation in normalized:
                self.repository.add_file_operation(
                    batch_id, operation.original_path, operation.new_path, operation.op_type, operation.file_hash
                )
        except Exception:
            self.repository.set_batch_status(batch_id, "planning_failed")
            raise
        return DryRunDiffTree(
            batch_id=batch_id,
            root_folder=str(root),
            operations=normalized,
            current_tree=[
                self._tree_node(root, name, children) for name, children in sorted(current_tree.items())
            ],
            tree=[self._tree_node(root, name, children) for name, children in sorted(tree.items())],
        )

    def record_generated_output(
        self,
        source_path: str | Path,
        output_path: str | Path,
        source_hash: str,
        created_directories: list[str] | None = None,
        source_paths: list[str] | None = None,
    ) -> dict[str, str]:
        """Register a user-requested generated file so its verified output can be undone."""
        source = Path(source_path).expanduser().resolve(strict=True)
        output = Path(output_path).expanduser().resolve(strict=True)
        if not source.is_file() or not output.is_file():
            raise ValueError("Conversion source and generated output must both be files")
        if source == output:
            raise ValueError("A generated conversion output cannot replace its source")
        if _file_hash(source) != source_hash:
            raise ValueError(f"Source changed during conversion: {source}")
        output_hash = _file_hash(output)
        batch_id = str(uuid.uuid4())
        root = output.parent
        summary = {
            "count": 1,
            "source_path": str(source),
            "output_path": str(output),
            "source_paths": source_paths or [str(source)],
            "source_hash": source_hash,
            "created_directories": created_directories or [],
        }
        self.repository.create_batch(batch_id, str(root), "convert", summary)
        op_id = self.repository.add_file_operation(
            batch_id, str(source), str(output), "create", output_hash
        )
        self.repository.set_operation_status(op_id, "completed")
        self.repository.set_batch_status(batch_id, "completed")
        return {"batch_id": batch_id, "status": "completed"}

    def execute_batch(
        self, batch_id: str, excluded_paths: list[str] | None = None
    ) -> dict[str, Any]:
        with self._lock:
            batch = self.repository.get_batch(batch_id)
            if batch is None:
                raise LookupError(f"Batch {batch_id} does not exist")
            if batch["status"] != "planned":
                raise ValueError(f"Batch {batch_id} cannot be executed from status {batch['status']}")
            root = Path(batch["root_folder"]).resolve(strict=True)
            all_operations = self.repository.get_operations(batch_id)
            excluded = {str(Path(path).resolve(strict=False)) for path in excluded_paths or []}
            planned_sources = {operation["original_path"] for operation in all_operations}
            unknown = excluded - planned_sources
            if unknown:
                raise ValueError(f"Excluded paths are not part of this plan: {', '.join(sorted(unknown))}")
            operations = [
                operation for operation in all_operations if operation["original_path"] not in excluded
            ]
            if not operations:
                raise ValueError("At least one planned operation must remain enabled")
            summary = batch["summary_json"]
            summary["count"] = len(operations)
            summary["skipped_count"] = len(excluded)
            self.repository.set_batch_summary(batch_id, summary)
            for operation in all_operations:
                if operation["original_path"] in excluded:
                    self.repository.set_operation_status(int(operation["op_id"]), "skipped")
            created: list[str] = []
            self.repository.set_batch_status(batch_id, "executing")
            try:
                for operation in operations:
                    source = Path(operation["original_path"]).resolve(strict=True)
                    target = Path(operation["new_path"]).resolve(strict=False)
                    self._assert_inside(root, source)
                    self._assert_inside(root, target)
                    if not source.is_file() or _file_hash(source) != operation["file_hash"]:
                        raise ValueError(f"Source hash verification failed: {source}")
                    if target.exists():
                        raise FileExistsError(f"Destination already exists: {target}")
                    missing: list[Path] = []
                    parent = target.parent
                    while not parent.exists() and parent != root:
                        missing.append(parent)
                        parent = parent.parent
                    if not parent.exists():
                        raise ValueError(f"Destination parent escapes or is missing under root: {target}")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    created.extend(str(path) for path in reversed(missing))
                    current = self.repository.get_batch(batch_id)
                    summary = current["summary_json"]
                    summary["created_directories"] = list(dict.fromkeys(created))
                    self.repository.set_batch_summary(batch_id, summary)
                    os.rename(source, target)
                    self.repository.set_operation_status(int(operation["op_id"]), "completed")
                self.repository.set_batch_status(batch_id, "completed")
                return {"batch_id": batch_id, "status": "completed", "completed_operations": len(operations)}
            except Exception as exc:
                logger.exception("Transaction batch {} failed; rolling back completed operations", batch_id)
                try:
                    self._rollback_completed(batch_id, root)
                    self.repository.set_batch_status(batch_id, "failed_rolled_back")
                except Exception as rollback_error:
                    self.repository.set_batch_status(batch_id, "recovery_required")
                    raise RuntimeError(
                        f"Batch failed ({exc}); automatic rollback also failed ({rollback_error})"
                    ) from rollback_error
                raise RuntimeError(f"Batch execution failed and completed operations were rolled back: {exc}") from exc

    def rollback_batch(self, batch_id: str) -> dict[str, Any]:
        with self._lock:
            batch = self.repository.get_batch(batch_id)
            if batch is None:
                raise LookupError(f"Batch {batch_id} does not exist")
            if batch["status"] not in {"completed", "recovery_required"}:
                raise ValueError(f"Batch {batch_id} cannot be rolled back from status {batch['status']}")
            root = Path(batch["root_folder"]).resolve(strict=True)
            self.repository.set_batch_status(batch_id, "rolling_back")
            try:
                count, missing = self._rollback_completed(batch_id, root)
                self.repository.set_batch_status(batch_id, "rolled_back")
                return {
                    "batch_id": batch_id,
                    "status": "rolled_back",
                    "rolled_back_operations": count,
                    "missing_files": missing,
                }
            except Exception:
                self.repository.set_batch_status(batch_id, "recovery_required")
                raise

    def _rollback_completed(self, batch_id: str, root: Path) -> tuple[int, list[str]]:
        operations = self.repository.get_operations(batch_id, reverse=True)
        rolled_back = 0
        missing: list[str] = []
        for operation in operations:
            if operation["status"] != "completed":
                continue
            source = Path(operation["original_path"]).resolve(strict=False)
            target = Path(operation["new_path"]).resolve(strict=False)
            self._assert_inside(root, target)
            if not target.exists():
                # The user deleted/moved the file after organizing. Do not abort: aborting would leave every
                # remaining file unrecoverable ("recovery_required" forever), so record it and carry on.
                logger.warning("Rollback target no longer exists, skipping: {}", target)
                self.repository.set_operation_status(int(operation["op_id"]), "missing")
                missing.append(str(target))
                continue
            if operation["op_type"] == "create":
                if not target.is_file() or _file_hash(target) != operation["file_hash"]:
                    raise ValueError(f"Generated output hash verification failed: {target}")
                target.unlink()
                self.repository.set_operation_status(int(operation["op_id"]), "rolled_back")
                rolled_back += 1
                continue
            self._assert_inside(root, source)
            if source.exists():
                raise FileExistsError(f"Cannot rollback because the original path is occupied: {source}")
            if not target.is_file() or _file_hash(target) != operation["file_hash"]:
                raise ValueError(f"Rollback target hash verification failed: {target}")
            source.parent.mkdir(parents=True, exist_ok=True)
            os.rename(target, source)
            self.repository.set_operation_status(int(operation["op_id"]), "rolled_back")
            rolled_back += 1
        batch = self.repository.get_batch(batch_id)
        for directory in sorted(
            (Path(path) for path in batch["summary_json"].get("created_directories", [])),
            key=lambda item: len(item.parts),
            reverse=True,
        ):
            try:
                directory.resolve(strict=False).relative_to(root)
                directory.rmdir()
            except (FileNotFoundError, OSError, ValueError):
                logger.debug("Created directory remains non-empty or is no longer available: {}", directory)
        return rolled_back, missing

    @staticmethod
    def _assert_inside(root: Path, path: Path) -> None:
        try:
            path.relative_to(root)
        except ValueError as exc:
            raise ValueError(f"Transaction path is outside its root folder: {path}") from exc

    @classmethod
    def _tree_node(cls, root: Path, name: str, children: dict[str, Any]) -> DiffTreeNode:
        operation = children.get("__operation__")
        return DiffTreeNode(
            name=name,
            path=str(root / name),
            action=operation["op_type"] if operation else "directory",
            children=[
                cls._tree_node(root / name, child_name, child)
                for child_name, child in sorted(children.items())
                if child_name != "__operation__"
            ],
        )


def operation_target_parents(operation: PlanOperation, root: Path) -> list[Path]:
    target = Path(operation.new_path)
    parents: list[Path] = []
    parent = target.parent
    while parent != root and root in parent.parents:
        parents.append(parent)
        parent = parent.parent
    return parents