"""Optional dependency lookups send only package coordinates to fixed services."""
import json
from pathlib import PurePosixPath
import re
from time import monotonic
from urllib.parse import quote

import httpx

from .findings import finding

PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)\s*==\s*([A-Za-z0-9][A-Za-z0-9.+!-]*)\s*(?:#.*)?$")
NPM = re.compile(r"(?:@[a-zA-Z0-9_.-]+/)?[a-zA-Z0-9][a-zA-Z0-9_.-]*")
VERSION = re.compile(r"\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.+-]+)?")
ADVISORY = re.compile(r"[A-Za-z0-9_.:-]{1,100}")
FIXED = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+!_-]{0,99}")


def advisory_record(client, advisory_id, cache, deadline, cancelled):
    if advisory_id not in cache and len(cache) < 12 and monotonic() < deadline and not cancelled():
        try:
            record = request_json(client, "GET", f"https://api.osv.dev/v1/vulns/{quote(advisory_id, safe='')}", deadline)
            cache[advisory_id] = record if record["id"] == advisory_id else None
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            cache[advisory_id] = None
    return cache.get(advisory_id)


def advisory_metadata(records, ecosystem, name, version, advisory_id):
    aliases, weaknesses, fixed = {advisory_id}, set(), set()
    severity = None
    for record in records:
        aliases.update(value for value in record.get("aliases", [])
                       if isinstance(value, str) and ADVISORY.fullmatch(value))
        meta = record.get("database_specific") or {}
        weaknesses.update(value for value in meta.get("cwe_ids", [])
                          if isinstance(value, str) and re.fullmatch(r"CWE-\d{1,8}", value))
        rating = str(meta.get("severity", "")).lower()
        if rating in {"critical", "high", "medium", "low"}:
            severity = max((rating, severity or rating), key=("low", "medium", "high", "critical").index)
        for affected in record.get("affected", []):
            package = affected.get("package", {})
            if package.get("ecosystem") != ecosystem or package.get("name", "").lower().replace("_", "-") != name.lower().replace("_", "-"):
                continue
            for version_range in affected.get("ranges", []):
                if version_range.get("type") in {"SEMVER", "ECOSYSTEM"}:
                    fixed.update(value for event in version_range.get("events", [])
                                 if isinstance(value := event.get("fixed"), str) and FIXED.fullmatch(value))
    return {"package": name, "ecosystem": ecosystem, "installed_version": version,
            "advisories": sorted(aliases)[:20], "cwe": sorted(weaknesses)[:20],
            "fixed_versions": sorted(fixed)[:20], "severity_source": "advisory" if severity else None}, severity


def coordinates(path, data):
    name = PurePosixPath(path).name
    source = data.decode("utf-8-sig")
    if name.startswith("requirements") and name.endswith(".txt"):
        valid = []
        skipped = 0
        for row, line in enumerate(source.splitlines(), 1):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            match = PIN.fullmatch(line.strip())
            if match and len(match[1]) <= 200 and len(match[2]) <= 100:
                valid.append(("PyPI", *match.groups(), row))
            else:
                skipped += 1
        return valid, skipped
    if name in {"package-lock.json", "npm-shrinkwrap.json"}:
        try:
            packages = json.loads(source).get("packages")
            if not isinstance(packages, dict):
                return [], 1
            rows = []
            skipped = 0
            for key, item in packages.items():
                if not key:
                    continue
                name = key.rsplit("node_modules/", 1)[-1]
                version = item.get("version", "") if isinstance(item, dict) else ""
                if (len(name) <= 214 and NPM.fullmatch(name) and isinstance(version, str)
                        and len(version) <= 100 and VERSION.fullmatch(version)):
                    rows.append(("npm", name, version, None))
                else:
                    skipped += 1
            return rows, skipped
        except (ValueError, AttributeError, RecursionError):
            return [], 1
    return [], int(name in {"pyproject.toml", "poetry.lock", "uv.lock", "package.json",
                           "go.mod", "Cargo.lock", "pom.xml", "Gemfile.lock", "composer.lock"})


def request_json(client, method, url, deadline, **kwargs):
    with client.stream(method, url, **kwargs) as response:
        if response.status_code == 404:
            return None
        response.raise_for_status()
        payload = bytearray()
        for chunk in response.iter_bytes(chunk_size=16384):
            if monotonic() > deadline or len(payload) + len(chunk) > 1024 * 1024:
                raise ValueError("Dependency response exceeded size or time limit")
            payload.extend(chunk)
        return json.loads(payload)


def canonical_advisories(client, ids, cache, deadline, cancelled):
    groups = []
    complete = True
    for advisory_id in sorted(ids):
        record = advisory_record(client, advisory_id, cache, deadline, cancelled)
        aliases = {alias for alias in ((record or {}).get("aliases") or [])
                   if isinstance(alias, str) and ADVISORY.fullmatch(alias)}
        if record is None and len(ids) > 1:
            complete = False
        group = {advisory_id, *aliases}
        overlapping = [item for item in groups if group & item]
        for item in overlapping:
            group.update(item)
            groups.remove(item)
        groups.append(group)
    order = lambda value: (not value.startswith("CVE-"), not value.startswith("GHSA-"), value)
    return [(min(group, key=order), [cache[value] for value in sorted(group) if cache.get(value)])
            for group in groups], complete


def scan(entries, opt_in, unsupported, cancelled, details=None):
    details = details if details is not None else {}
    details.update({"opted_in": opt_in, "unsupported_entries": unsupported, "candidate_entries": 0,
                    "osv_checked": 0, "registry_checked": 0, "reasons": []})
    coverage = dict.fromkeys(("osv", "registry"), "UNVERIFIED")
    if not opt_in:
        details["reasons"].append("Public dependency lookup was disabled for this run.")
        return [], coverage
    if not entries:
        details["reasons"].append("No supported exact package versions were found.")
        return [], dict.fromkeys(coverage, "UNVERIFIED" if unsupported else "NOT_SUPPORTED")
    deadline = monotonic() + 20
    findings = []
    items = sorted(set(entries), key=lambda entry: (*entry[:4], entry[4] or 0))
    by_coordinate = {}
    for ecosystem, name, version, path, line in items:
        by_coordinate.setdefault((ecosystem, name, version), []).append((path, line))
    selected = list(by_coordinate)[:50]
    details["candidate_entries"] = len(by_coordinate)
    if unsupported:
        details["reasons"].append("Some dependency declarations or manifests were unsupported.")
    if len(by_coordinate) > len(selected):
        details["reasons"].append("OSV request limit reached. Some versions were not queried.")
    with httpx.Client(timeout=3, trust_env=False, follow_redirects=False) as client:
        if cancelled():
            return findings, coverage
        try:
            response = request_json(client, "POST", "https://api.osv.dev/v1/querybatch", deadline,
                                    json={"queries": [{"package": {"ecosystem": ecosystem, "name": name},
                                                       "version": version}
                                                      for ecosystem, name, version in selected]})
            results = response["results"]
            if len(results) != len(selected):
                raise ValueError("Unexpected OSV response length")
            details["osv_checked"] = len(results)
            incomplete = bool(unsupported or len(by_coordinate) > len(selected))
            cache = {}
            for entry, result in zip(selected, results):
                ecosystem, name, version = entry
                if result.get("next_page_token"):
                    incomplete = True
                    message = "OSV returned additional advisory pages that were not fetched."
                    if message not in details["reasons"]:
                        details["reasons"].append(message)
                ids = set()
                for advisory in result.get("vulns", []):
                    advisory_id = advisory.get("id", "")
                    if isinstance(advisory_id, str) and ADVISORY.fullmatch(advisory_id):
                        ids.add(advisory_id)
                    else:
                        incomplete = True
                canonical, complete = canonical_advisories(client, ids, cache, deadline, cancelled)
                incomplete |= not complete
                if not complete and "Some OSV advisory aliases could not be verified." not in details["reasons"]:
                    details["reasons"].append("Some OSV advisory aliases could not be verified.")
                for advisory_id, records in canonical:
                    try:
                        metadata, rating = advisory_metadata(records, ecosystem, name, version, advisory_id)
                    except (TypeError, ValueError, AttributeError):
                        metadata, rating = advisory_metadata([], ecosystem, name, version, advisory_id)
                    for path, line in by_coordinate[entry]:
                        item = finding("security", "osv:" + advisory_id, path, "dependency",
                                            line, line, f"OSV {advisory_id} matched an exact version",
                                            "A public advisory lists this version as affected.",
                                            "Impact depends on how the affected dependency is used.",
                                            "Review the advisory and upgrade to a fixed version.",
                                            severity=rating or "medium", confidence="high", detector="osv",
                                            status="CONFIRMED", identity=entry)
                        item["dependency"] = metadata
                        findings.append(item)
            coverage["osv"] = "UNVERIFIED" if incomplete else "PASSED"
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            coverage["osv"] = "UNVERIFIED"
            details["reasons"].append("The OSV response could not be fully processed.")
        # Only package-metadata 404s are missing-package signals. Outages are unverified.
        checked = set()
        ok = True
        for ecosystem, name, version in selected:
            if (ecosystem, name) in checked:
                continue
            if cancelled() or monotonic() >= deadline or len(checked) >= 10:
                ok = False
                details["reasons"].append("Registry lookup reached its request or time limit.")
                break
            checked.add((ecosystem, name))
            url = (f"https://pypi.org/pypi/{quote(name, safe='')}/json" if ecosystem == "PyPI"
                   else f"https://registry.npmjs.org/{quote(name, safe='')}")
            try:
                with client.stream("GET", url) as response:
                    if response.status_code == 404:
                        for path, line in by_coordinate[(ecosystem, name, version)]:
                            item = finding("security", "registry-missing", path, "dependency",
                                                line, line, "Public registry returned HTTP 404",
                                                "The declared package was absent from the public registry.",
                                                "The dependency may be private, misspelled, or unregistered.",
                                                "Verify the intended registry and package identity.",
                                                confidence="medium", detector="registry", identity=(ecosystem, name))
                            item["dependency"] = advisory_metadata([], ecosystem, name, version, "")[0]
                            item["dependency"]["advisories"] = []
                            findings.append(item)
                    else:
                        response.raise_for_status()
                    details["registry_checked"] += 1
            except httpx.HTTPError:
                ok = False
                if "Some public registry requests failed." not in details["reasons"]:
                    details["reasons"].append("Some public registry requests failed.")
        if ok and not unsupported and len(by_coordinate) == len(selected):
            coverage["registry"] = "PASSED"
    return findings, coverage
