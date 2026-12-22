"""Naming of subprocesses (method step 5).

* ``fallback_name``: deterministic name without an LLM (most frequent activity).
* ``NamingService``: optional LLM naming. It only produces *labels* for
  clusters that the clustering step already fixed; it never sees or changes
  the partition itself (course rule: LLM only for helper tasks).

Guarantees:
* Batching: all clusters go into one request per ``batch_size`` clusters.
* Caching: names are cached on disk per (activity set, model, prompt version).
* Never fails: no key, a timeout, an HTTP error or an invalid reply only
  causes the affected clusters to keep their fallback names (+ a warning).

Source: semantic layer on top of a structural clustering
-> Patent US 12,591,599 "Semantic clustering for process discovery graphs".
ADDED by us: naming-only use of the LLM, batching, on-disk cache, strict
JSON validation and the deterministic fallback.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from app.llm.cache import NameCache, cache_key
from app.llm.provider import LLMProvider

PROMPT_VERSION = "naming_v1"
PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
# The prompt asks for 2-4 words; validation accepts 1-5 so that a slightly
# shorter/longer but sensible name is not thrown away.
MIN_NAME_WORDS, MAX_NAME_WORDS = 1, 5
MAX_NAME_CHARS = 60
MAX_DESCRIPTION_CHARS = 240

NameSource = Literal["llm", "cache", "fallback"]

# The reply shape the prompt asks for, for providers that can enforce a schema.
# ``parse_reply`` still checks what a schema cannot express (ids, name length).
REPLY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "clusters": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "name": {"type": "string"},
                    "short_description": {"type": "string"},
                },
                "required": ["id", "name", "short_description"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["clusters"],
    "additionalProperties": False,
}


def fallback_name(activities: list[str], activity_counts: dict[str, int], index: int) -> str:
    """Name a subprocess after its most frequent activity, e.g. ``"Test Repair +2"``.

    Falls back to ``"Subprocess <index>"`` if no counts are available.
    """
    if not activities:
        return f"Subprocess {index}"
    top = max(activities, key=lambda a: (activity_counts.get(a, 0), a))
    if activity_counts.get(top, 0) == 0:
        return f"Subprocess {index}"
    rest = len(activities) - 1
    return f"{top} +{rest}" if rest else top


# --------------------------------------------------------------------------- #
# Input / output types
# --------------------------------------------------------------------------- #
@dataclass
class ClusterInfo:
    """Everything the LLM may see about one cluster."""

    id: str
    activities: list[str]  # all activities below the cluster, most frequent first
    transitions: list[tuple[str, str, int]] = field(default_factory=list)  # most frequent inner edges
    parent: str = "top level"  # provisional label of the parent cluster
    siblings: list[str] = field(default_factory=list)  # provisional labels of sibling clusters
    fallback: str = ""  # name used if the LLM gives nothing usable


@dataclass
class ClusterName:
    name: str
    short_description: str | None
    source: NameSource
    model: str | None = None


# --------------------------------------------------------------------------- #
# Prompt
# --------------------------------------------------------------------------- #
def load_prompt(version: str = PROMPT_VERSION) -> tuple[str, str]:
    """Return (system, user template) from ``prompts/<version>.txt``."""
    text = (PROMPTS_DIR / f"{version}.txt").read_text(encoding="utf-8")
    _, rest = text.split("=== SYSTEM ===", 1)
    system, user = rest.split("=== USER ===", 1)
    return system.strip(), user.strip()


def render_user_prompt(template: str, clusters: list[ClusterInfo], process_context: str) -> str:
    payload = [
        {
            "id": c.id,
            "activities": c.activities,
            "frequent_transitions": [f"{a} -> {b} ({f})" for a, b, f in c.transitions],
            "parent": c.parent,
            "siblings": c.siblings,
        }
        for c in clusters
    ]
    # str.replace, not str.format: the template itself contains JSON braces.
    return template.replace("{process_context}", process_context).replace(
        "{clusters_json}", json.dumps(payload, ensure_ascii=False, indent=1)
    )


# --------------------------------------------------------------------------- #
# Validation of the reply
# --------------------------------------------------------------------------- #
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def clean_name(raw: object) -> str | None:
    """Normalise a proposed name; None if it breaks the rules (1-5 words, <= 60 chars, one line)."""
    if not isinstance(raw, str):
        return None
    name = " ".join(raw.replace("\n", " ").split()).strip(" \"'.")
    words = name.split(" ")
    if not name or len(name) > MAX_NAME_CHARS or not MIN_NAME_WORDS <= len(words) <= MAX_NAME_WORDS:
        return None
    return name


def parse_reply(raw: str, expected_ids: list[str]) -> tuple[dict[str, tuple[str, str]], list[str]]:
    """Parse and validate a reply.

    Accepted shapes: ``{"clusters": [{"id", "name", "short_description"}, ...]}``,
    or, when exactly one cluster was asked for, ``{"name", "short_description"}``.
    Returns ({cluster id: (name, description)} for the valid entries, problems).
    """
    problems: list[str] = []
    text = _FENCE.sub("", raw.strip())
    try:
        data = json.loads(text)
    except ValueError:
        return {}, ["reply is not valid JSON"]
    if isinstance(data, dict) and "clusters" not in data and len(expected_ids) == 1 and "name" in data:
        data = {"clusters": [{**data, "id": expected_ids[0]}]}
    items = data.get("clusters") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return {}, ['reply has no "clusters" list']

    wanted = set(expected_ids)
    out: dict[str, tuple[str, str]] = {}
    for item in items:
        if not isinstance(item, dict):
            problems.append("an entry is not an object")
            continue
        cid = item.get("id")
        if cid not in wanted or cid in out:
            problems.append(f"unexpected or duplicate id {cid!r}")
            continue
        name = clean_name(item.get("name"))
        if name is None:
            problems.append(f"{cid}: invalid name {item.get('name')!r}")
            continue
        desc = item.get("short_description")
        desc = " ".join(desc.split())[:MAX_DESCRIPTION_CHARS] if isinstance(desc, str) else ""
        out[cid] = (name, desc)
    missing = wanted - out.keys()
    if missing:
        problems.append(f"no valid name for {len(missing)} cluster(s)")
    return out, problems


# --------------------------------------------------------------------------- #
# Service
# --------------------------------------------------------------------------- #
class NamingService:
    """Names clusters with an LLM, using the cache first and the fallback last."""

    def __init__(
        self,
        provider: LLMProvider | None,
        cache: NameCache | None,
        model: str,
        prompt_version: str = PROMPT_VERSION,
        batch_size: int = 25,
    ) -> None:
        self.provider = provider
        self.cache = cache
        self.model = provider.model if provider is not None else model
        self.prompt_version = prompt_version
        self.batch_size = max(1, batch_size)

    @property
    def available(self) -> bool:
        """True if new names can be requested (an API key is configured)."""
        return self.provider is not None

    def name_clusters(
        self, clusters: list[ClusterInfo], process_context: str = "an event log"
    ) -> tuple[dict[str, ClusterName], list[str]]:
        """Return a name for every cluster plus human-readable warnings. Never raises."""
        names: dict[str, ClusterName] = {}
        warnings: list[str] = []
        todo: list[ClusterInfo] = []

        for c in clusters:
            hit = self.cache.get(self._key(c)) if self.cache is not None else None
            if hit:
                names[c.id] = ClusterName(hit["name"], hit.get("short_description"), "cache", self.model)
            else:
                todo.append(c)

        if todo and self.provider is None:
            warnings.append(
                f"LLM naming: no API key configured; {len(todo)} cluster(s) keep fallback names."
            )
        elif todo:
            try:
                system, template = load_prompt(self.prompt_version)
            except (OSError, ValueError) as exc:
                warnings.append(f"LLM naming: prompt {self.prompt_version} unreadable ({exc}).")
                system = template = ""
            if template:
                for start in range(0, len(todo), self.batch_size):
                    batch = todo[start : start + self.batch_size]
                    self._name_batch(batch, system, template, process_context, names, warnings)

        for c in clusters:
            names.setdefault(c.id, ClusterName(c.fallback, None, "fallback"))
        return names, warnings

    def _key(self, c: ClusterInfo) -> str:
        return cache_key(c.activities, self.model, self.prompt_version)

    def _name_batch(
        self,
        batch: list[ClusterInfo],
        system: str,
        template: str,
        process_context: str,
        names: dict[str, ClusterName],
        warnings: list[str],
    ) -> None:
        assert self.provider is not None
        try:
            raw = self.provider.complete(system, render_user_prompt(template, batch, process_context))
        except Exception as exc:  # noqa: BLE001 - the LLM must never break the app
            warnings.append(f"LLM naming failed ({exc}); {len(batch)} cluster(s) keep fallback names.")
            return
        valid, problems = parse_reply(raw, [c.id for c in batch])
        if problems:
            warnings.append(f"LLM naming: {'; '.join(problems[:3])}.")
        for c in batch:
            if c.id not in valid:
                continue
            name, desc = valid[c.id]
            names[c.id] = ClusterName(name, desc, "llm", self.model)
            if self.cache is not None:  # (an empty NameCache is falsy: it has __len__)
                self.cache.put(
                    self._key(c),
                    {
                        "name": name,
                        "short_description": desc,
                        "model": self.model,
                        "prompt_version": self.prompt_version,
                        "activities": sorted(set(c.activities)),
                    },
                )
