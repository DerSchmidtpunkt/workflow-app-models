#!/usr/bin/env python3
"""Checks a model list before it is published.

Offline, it checks what the app checks itself (format version, safe paths, SHA-256 checksums) and more: unique ids,
the required fields, a date. With --online it also asks Hugging Face whether every file exists at the pinned revision
with exactly this size and checksum. Large (LFS) files are checked through the API; small files are downloaded and
hashed, since the API only gives their Git hash.

Usage: python3 scripts/validate.py [--online] [v1/local-models.json]
Only the standard library is used.
"""

import hashlib
import json
import re
import sys
import urllib.parse
import urllib.request

SUPPORTED_FORMAT_VERSION = 1
PLATFORMS = {"macOS", "iOS"}
CAPABILITIES = {"tools", "structuredOutput", "vision", "reasoning"}
# The optional `defaults` of a model: the allowed types and, for numbers, the range the app accepts.
DEFAULTS = {
    "temperature": ((int, float), (0, 2)), "topP": ((int, float), (0.05, 1)), "topK": (int, (1, 200)),
    "reasoning": (bool, None), "toolHints": (str, None),
}
REQUIRED = {
    "id": str, "name": str, "summary": str, "repo": str, "revision": str, "platforms": list,
    "minimumMemoryGB": int, "capabilities": list, "extraEOSTokens": list, "license": str,
    "licenseURL": str, "files": list,
}
SHA256 = re.compile(r"^[0-9a-f]{64}$")
REVISION = re.compile(r"^[0-9a-f]{40}$")
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ID = re.compile(r"^[a-z0-9][a-z0-9.\-]*$")


def safe_path(path):
    parts = path.split("/")
    return bool(path) and not path.startswith("/") and ".." not in parts and "" not in parts


def check_defaults(model):
    """A value of the wrong type would make the app refuse the whole list, so this is strict."""
    if "defaults" not in model:
        return []
    defaults = model["defaults"]
    if not isinstance(defaults, dict):
        return ["defaults must be an object"]
    errors = []
    for key, value in defaults.items():
        if key not in DEFAULTS:
            errors.append(f"defaults: unknown key {key!r}")
            continue
        kind, limits = DEFAULTS[key]
        # In Python True counts as a number, in the list it doesn't.
        if not isinstance(value, kind) or (isinstance(value, bool) and kind is not bool):
            errors.append(f"defaults: {key} has the wrong type")
        elif limits and not limits[0] <= value <= limits[1]:
            errors.append(f"defaults: {key} must be between {limits[0]} and {limits[1]}")
    if "topP" in defaults and "topK" in defaults:
        errors.append("defaults: only one of topP and topK can be set")
    if defaults.get("reasoning") is True and "reasoning" not in model["capabilities"]:
        errors.append("defaults: reasoning needs the reasoning capability")
    return errors


def check_summaries(model):
    """The optional translations of `summary`. Strict for the same reason as the defaults."""
    if "summaries" not in model:
        return []
    summaries = model["summaries"]
    if not isinstance(summaries, dict):
        return ["summaries must be an object"]
    errors = []
    for language, text in summaries.items():
        if not re.match(r"^[a-z]{2}$", language) or language == "en":
            errors.append(f"summaries: {language!r} must be a two-letter language code other than en")
        if not isinstance(text, str) or not text:
            errors.append(f"summaries: {language} must be a non-empty text")
    return errors


def check_offline(catalog):
    errors = []
    if catalog.get("formatVersion") != SUPPORTED_FORMAT_VERSION:
        errors.append(f"formatVersion must be {SUPPORTED_FORMAT_VERSION} in this folder")
    updated = catalog.get("updated")
    if not isinstance(updated, str) or not DAY.match(updated):
        errors.append("updated must be the day of the change, as YYYY-MM-DD")
    models = catalog.get("models")
    if not isinstance(models, list) or not models:
        return errors + ["models must be a non-empty list"]

    seen = set()
    for index, model in enumerate(models):
        where = f"models[{index}] ({model.get('id', '?')})"
        for key, kind in REQUIRED.items():
            if not isinstance(model.get(key), kind) or isinstance(model.get(key), bool):
                errors.append(f"{where}: {key} is missing or not a {kind.__name__}")
        if errors and errors[-1].startswith(where):
            continue
        if not ID.match(model["id"]):
            errors.append(f"{where}: id may only have lowercase letters, digits, dots and dashes")
        if model["id"] in seen:
            errors.append(f"{where}: id is used twice")
        seen.add(model["id"])
        if len(model["repo"].split("/")) != 2:
            errors.append(f"{where}: repo must be owner/name")
        if not REVISION.match(model["revision"]):
            errors.append(f"{where}: revision must be a full 40-character commit hash")
        if not model["platforms"] or not set(model["platforms"]) <= PLATFORMS:
            errors.append(f"{where}: platforms must be some of {sorted(PLATFORMS)}")
        if not set(model["capabilities"]) <= CAPABILITIES:
            errors.append(f"{where}: unknown capability")
        errors += [f"{where}: {error}" for error in check_defaults(model) + check_summaries(model)]
        if model["minimumMemoryGB"] < 4:
            errors.append(f"{where}: minimumMemoryGB looks wrong")
        if not model["licenseURL"].startswith("https://"):
            errors.append(f"{where}: licenseURL must be https")
        paths = [f.get("path", "") for f in model["files"]]
        if "config.json" not in paths:
            errors.append(f"{where}: config.json is missing")
        if not any(p.endswith(".safetensors") for p in paths):
            errors.append(f"{where}: no .safetensors file")
        if len(set(paths)) != len(paths):
            errors.append(f"{where}: a file is listed twice")
        for file in model["files"]:
            path = file.get("path", "")
            if not isinstance(path, str) or not safe_path(path):
                errors.append(f"{where}: unsafe path {path!r}")
            if not isinstance(file.get("size"), int) or file["size"] <= 0:
                errors.append(f"{where}: {path}: size must be a positive number")
            if not isinstance(file.get("sha256"), str) or not SHA256.match(file["sha256"]):
                errors.append(f"{where}: {path}: sha256 must be 64 lowercase hex digits")
    return errors


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "workflow-app-models-validator"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def check_online(catalog):
    errors = []
    for model in catalog["models"]:
        repo, revision = model["repo"], model["revision"]
        where = model["id"]
        quoted_repo = urllib.parse.quote(repo)
        try:
            tree = json.loads(fetch(f"https://huggingface.co/api/models/{quoted_repo}/tree/{revision}?recursive=true"))
        except Exception as error:  # noqa: BLE001 - any failure is a finding
            errors.append(f"{where}: can't read {repo} at {revision}: {error}")
            continue
        remote = {entry["path"]: entry for entry in tree if entry.get("type") == "file"}
        for file in model["files"]:
            path = file["path"]
            entry = remote.get(path)
            if entry is None:
                errors.append(f"{where}: {path} doesn't exist at this revision")
                continue
            if entry.get("size") != file["size"]:
                errors.append(f"{where}: {path}: size is {entry.get('size')}, the list says {file['size']}")
                continue
            lfs = entry.get("lfs")
            if lfs:
                actual = lfs.get("oid")
            else:
                url = f"https://huggingface.co/{quoted_repo}/resolve/{revision}/{urllib.parse.quote(path)}"
                try:
                    actual = hashlib.sha256(fetch(url)).hexdigest()
                except Exception as error:  # noqa: BLE001
                    errors.append(f"{where}: can't download {path}: {error}")
                    continue
            if actual != file["sha256"]:
                errors.append(f"{where}: {path}: sha256 is {actual}, the list says {file['sha256']}")
        print(f"checked {where}")
    return errors


def main(arguments):
    online = "--online" in arguments
    paths = [a for a in arguments if not a.startswith("--")] or ["v1/local-models.json"]
    failed = False
    for path in paths:
        try:
            with open(path, encoding="utf-8") as handle:
                catalog = json.load(handle)
        except (OSError, json.JSONDecodeError) as error:
            print(f"{path}: {error}")
            failed = True
            continue
        errors = check_offline(catalog)
        if online and not errors:
            errors = check_online(catalog)
        for error in errors:
            print(f"{path}: {error}")
        if errors:
            failed = True
        else:
            print(f"{path}: OK ({len(catalog['models'])} models)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
