# Copyright (c) 2026 Num58
# SPDX-License-Identifier: MIT
"""Portable catalog snapshots; machine settings and credentials stay local."""

from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

import desktop_core as core


MAX_BYTES = 1_000_000_000
MAX_ITEMS = 20_000


def skill_key(row):
    return "skill-" + sha256(row["id"].encode()).hexdigest()


def export_bundle(target, state, data):
    if target.resolve().is_relative_to(data.resolve()):
        raise ValueError("请把备份保存在数据目录外。")
    with tempfile.TemporaryDirectory(prefix=".arsenal-export-", dir=target.parent) as tmp:
        path = Path(tmp) / "backup.zip"
        size = files = 0
        with ZipFile(path, "w", ZIP_DEFLATED) as archive:
            archive.writestr("catalog.json", json.dumps(state, ensure_ascii=False))
            for row in state["records"]:
                source = core.skill_source(row, data) if row["type"] == "skill" else None
                if not source:
                    continue
                for local, relative in core.skill_files(source, Path(tmp) / "skills" / skill_key(row)):
                    size += local.stat().st_size
                    files += 1
                    if size > MAX_BYTES or files >= MAX_ITEMS:
                        raise ValueError("备份资源超过 1 GB 或文件数上限。")
                    archive.write(local, f"skills/{skill_key(row)}/{relative.as_posix()}")
        os.replace(path, target)


def read_bundle(archive):
    infos = archive.infolist()
    if len(infos) > MAX_ITEMS or sum(info.file_size for info in infos) > MAX_BYTES:
        raise ValueError("备份资源超过大小或文件数上限。")
    catalog = [info for info in infos if info.filename == "catalog.json"]
    if len(catalog) != 1 or catalog[0].file_size > 60_000_000:
        raise ValueError("备份目录缺失或超过大小限制。")
    state = core.verify_state(json.loads(archive.read(catalog[0])))
    valid = {skill_key(row) for row in state["records"] if row["type"] == "skill"}
    members = {}
    seen = set()
    for info in infos:
        if info is catalog[0]:
            continue
        parts = info.filename.split("/")
        if (len(parts) < 3 or parts[0] != "skills" or parts[1] not in valid
                or any(not safe_part(part) for part in parts) or info.filename.casefold() in seen
                or info.flag_bits & 1):
            raise ValueError("备份包含无效或重复的资源路径。")
        seen.add(info.filename.casefold())
        members.setdefault(parts[1], []).append((tuple(parts[2:]), info))
    if any(not any(parts == ("SKILL.md",) for parts, _ in files) for files in members.values()):
        raise ValueError("备份中的 Skill 包缺少 SKILL.md。")
    return state, members


def safe_part(part):
    return (bool(part) and part not in (".", "..") and not part.endswith((" ", "."))
            and not re.search(r'[<>:"\\|?*\x00-\x1f]', part)
            and not re.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\..*)?", part))


def preview(target):
    with ZipFile(target) as archive:
        state, members = read_bundle(archive)
        rows = state["records"]
        missing_skills = [row["name"] for row in rows if row["type"] == "skill" and skill_key(row) not in members]
        missing_projects = [row["name"] for row in rows if row["type"] == "project" and row.get("source")
                            and not Path(row["source"]).exists()]
        token = (target.stat().st_size, target.stat().st_mtime_ns)
        return len(rows), len(members), missing_skills, missing_projects, token


def restore_bundle(target, catalog, revision, token):
    if (target.stat().st_size, target.stat().st_mtime_ns) != token:
        raise ValueError("备份已变化，请重新预览。")
    data = catalog.parent
    data.mkdir(parents=True, exist_ok=True)
    storage = data / "skills"
    if os.path.lexists(storage) and (core.linklike(storage) or not storage.is_dir()):
        raise ValueError("Skill 存档目录不是普通目录。")
    with ZipFile(target) as archive, tempfile.TemporaryDirectory(prefix=".arsenal-restore-", dir=data) as tmp:
        state, members = read_bundle(archive)
        stage = Path(tmp)
        new = []
        for key, files in members.items():
            current = storage / key
            if os.path.lexists(current):
                if core.linklike(current) or not current.is_dir():
                    raise ValueError("Skill 存档目录包含重定向。")
                source = current / "SKILL.md"
                actual = {part.parts: path for path, part in core.skill_files(source, stage / key)}
                if set(actual) != {parts for parts, _ in files} or any(
                    actual[parts].read_bytes() != archive.read(info) for parts, info in files
                ):
                    raise ValueError("同一 Skill 已有不同的本机归档。请使用另一个数据目录恢复。")
                continue
            new.append(key)
            for parts, info in files:
                path = stage.joinpath(key, *parts)
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as sink, archive.open(info) as member:
                    shutil.copyfileobj(member, sink)
        if core.load_catalog(catalog)["revision"] != revision:
            raise ValueError("目录已更新，请重新预览。")
        state["revision"] = revision + 1
        storage.mkdir(exist_ok=True)
        moved = []
        try:
            for key in new:
                (stage / key).rename(storage / key)
                moved.append(key)
            core.atomic_json(catalog, state)
        except (OSError, ValueError):
            for key in reversed(moved):
                (storage / key).rename(stage / key)
            raise
        return state
