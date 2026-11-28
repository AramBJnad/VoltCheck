"""S1 (deterministic part): flatten a checklist into fillable targets.

Task units follow checklist.types.ts:
- Radio: the item is one task (types.ts:94)
- Checkbox: every part is a task (types.ts:80)
- Image: every slot (part) is a task (types.ts:110)
- Freetext: the item is one task (types.ts:129)
- Signature: one task, never filled by the app (types.ts:142)
Title, Description and the display-only types have nothing to fill.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from typing import Optional

from .model import Checklist

_TAG = re.compile(r"<[^>]+>")
_MD = re.compile(r"(\*\*|__|\*|_|`)")


def clean(text: str) -> str:
    """Plain text for prompts: drop HTML tags such as <mark> and Markdown emphasis."""
    return re.sub(r"\s+", " ", _MD.sub("", _TAG.sub("", text or ""))).strip()


@dataclass
class ItemRef:
    item_id: str
    item_type: str
    block_index: int
    segment_index: int
    item_index: int
    block_name: str
    segment_name: str
    title: str
    description: str
    required: Optional[bool]
    options: list[dict] = field(default_factory=list)   # Radio/Checkbox parts: {id, text, required?}
    slots: list[dict] = field(default_factory=list)     # Image parts: {id, title, description, required, max, allowed}
    is_single_line: bool = False
    locks_segment: bool = False
    signing_person_type: Optional[str] = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Compiled:
    template_hash: str
    items: list[ItemRef]                 # every item, display order
    fillable: list[ItemRef]              # Radio, Checkbox, Freetext, Image
    slots: list[dict]                    # all image slots across the checklist (with item context)
    context_notes: list[dict]            # Description items (instructions worth giving the model)

    def item(self, item_id: str) -> Optional[ItemRef]:
        return next((i for i in self.items if i.item_id == item_id), None)

    def segment_items(self, bi: int, si: int) -> list[ItemRef]:
        return [i for i in self.items if i.block_index == bi and i.segment_index == si]


def template_hash(raw: dict) -> str:
    return hashlib.sha256(json.dumps(raw, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def compile_checklist(cl: Checklist, raw: dict) -> Compiled:
    items: list[ItemRef] = []
    slots: list[dict] = []
    notes: list[dict] = []
    for bi, block in enumerate(cl.blocks):
        for si, seg in enumerate(block.segments):
            for ii, it in enumerate(seg.items):
                ref = ItemRef(
                    item_id=it.id, item_type=it.type, block_index=bi, segment_index=si, item_index=ii,
                    block_name=block.name, segment_name=seg.name, title=getattr(it, "title", ""),
                    description=clean(getattr(it, "description", "")),
                    required=getattr(it, "required", None),
                )
                if it.type == "Radio":
                    ref.options = [{"id": p.id, "text": p.text} for p in it.parts]
                elif it.type == "Checkbox":
                    ref.options = [{"id": p.id, "text": p.text, "required": p.required} for p in it.parts]
                elif it.type == "Image":
                    ref.slots = [{
                        "id": p.id, "title": p.title, "description": clean(p.description), "required": p.required,
                        "max": p.maxAttachments, "allowed": p.allowedAttachmentType,
                    } for p in it.parts]
                    for s in ref.slots:
                        slots.append({**s, "item_id": it.id, "item_title": ref.title,
                                      "item_description": ref.description, "segment": seg.name, "block": block.name})
                elif it.type == "Freetext":
                    ref.is_single_line = it.isSingleLine
                elif it.type == "Signature":
                    ref.locks_segment = it.locksSegment
                    ref.signing_person_type = it.signingPersonType
                elif it.type == "Description":
                    notes.append({"item_id": it.id, "segment": seg.name, "title": ref.title, "text": ref.description})
                items.append(ref)
    fillable = [i for i in items if i.item_type in ("Radio", "Checkbox", "Freetext", "Image")]
    return Compiled(template_hash(raw), items, fillable, slots, notes)


def task_count(compiled: Compiled) -> int:
    n = 0
    for i in compiled.items:
        if i.item_type in ("Radio", "Freetext", "Signature"):
            n += 1
        elif i.item_type == "Checkbox":
            n += len(i.options)
        elif i.item_type == "Image":
            n += len(i.slots)
    return n
