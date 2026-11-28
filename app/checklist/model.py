"""Pydantic mirror of checklist.types.ts.

Every type, field and allowed value here comes from checklist.types.ts. Field comments cite the
line they mirror. tests/test_checklist.py checks the enums against the .ts file so the two cannot drift.
"""
from __future__ import annotations

from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field

# --- enums (types.ts:195-260) -------------------------------------------------------------
ChecklistParentType = Literal[
    "h360Request", "h360Offer", "h360Installation",
    "b360Request", "b360Offer", "b360Installation",
    "electricalRequest", "electricalOffer", "electricalInstallation",
]
CHECKLIST_PARENT_TYPES: tuple[str, ...] = ChecklistParentType.__args__  # type: ignore[attr-defined]

AllowedAttachmentType = Literal["Image", "Pdf", "Video", "Both", "All"]  # types.ts:207

SolarComponentType = Literal[
    "Module", "AccessoryToModule", "ModuleFrameConstruction", "Inverter", "AccessoryToInverter",
    "Microinverter", "Optimizer", "VirtualBattery", "BatteryStorage", "AccessoryToBatteryStorage",
    "AllInOneEnergyStorageSystem", "Wallbox", "AccessoryToWallbox", "Heatpump", "AirHeatpump",
    "WarmwaterHeatpump", "AccessoryToHeatpump", "HeatingStorage", "WarmwaterStorage", "HeatingRod",
    "Radiator", "IndoorUnitAirHeatpump", "ServiceFee", "InstallationFee", "McsMountingSystem",
    "HeatpumpPipe", "Other",
]
SolarOptionComponentDrawType = Literal[
    "Chimney", "Dormer", "FullDormer", "TriangleLeft", "TriangleRight", "Roof", "CustomBackgroundImage",
    "PanelArea", "PanelAreaHorizontal", "PanelAreaHorizontalTwoSided", "Measurement", "NoPanelArea",
    "NoPanelAreaPolygon", "Tree", "Window", "BackgroundImage", "Panel", "HeatPump", "Parcel", "String",
    "Inverter", "Microinverter",
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- conditions (types.ts:63-76) -----------------------------------------------------------
class Condition(_Strict):
    type: Literal["partFilled"]
    filled: bool
    itemId: str
    partId: str


class ConditionalAction(_Strict):
    action: Literal["show", "hide"]
    condition: Condition


# --- parts ---------------------------------------------------------------------------------
class CheckboxPart(_Strict):  # types.ts:87
    id: str
    text: str
    required: bool


class RadioPart(_Strict):  # types.ts:105
    id: str
    text: str


class ImagePart(_Strict):  # types.ts:117
    id: str
    title: str
    description: str
    required: bool
    maxAttachments: int = Field(ge=1, le=50)  # "The most files the slot takes, 1 to 50"
    allowedAttachmentType: AllowedAttachmentType


# --- items (types.ts:51-191) ---------------------------------------------------------------
class _Item(_Strict):
    id: str
    conditionalAction: Optional[ConditionalAction] = None


class CheckboxItem(_Item):
    type: Literal["Checkbox"]
    title: str
    description: str
    parts: list[CheckboxPart]


class RadioItem(_Item):
    type: Literal["Radio"]
    title: str
    description: str
    required: bool
    isDropdown: bool
    parts: list[RadioPart]


class ImageItem(_Item):
    type: Literal["Image"]
    title: str
    description: str
    parts: list[ImagePart]


class FreetextItem(_Item):
    type: Literal["Freetext"]
    title: str
    description: str
    required: bool
    rows: int
    isSingleLine: bool


class SignatureItem(_Item):
    type: Literal["Signature"]
    title: str
    description: str
    required: bool
    locksSegment: bool
    signingPersonType: Literal["User", "Customer", "Other"]


class TitleItem(_Item):
    type: Literal["Title"]
    title: str


class DescriptionItem(_Item):
    type: Literal["Description"]
    title: str
    description: str


class PlannedLayoutItem(_Item):
    type: Literal["PlannedLayout"]
    title: str
    itemsToShow: list[SolarOptionComponentDrawType]


class DatasheetsItem(_Item):
    type: Literal["Datasheets"]
    title: str
    datasheetItemsToShow: list[SolarComponentType]
    warrantyItemsToShow: list[SolarComponentType]
    instructionItemsToShow: list[SolarComponentType]


class ComponentListItem(_Item):
    type: Literal["ComponentList"]
    title: str
    itemsToShow: list[SolarComponentType]


class CircuitPlanItem(_Item):
    type: Literal["CircuitPlan"]
    title: str


ChecklistItem = Annotated[
    Union[
        CheckboxItem, RadioItem, ImageItem, FreetextItem, SignatureItem, TitleItem, DescriptionItem,
        PlannedLayoutItem, DatasheetsItem, ComponentListItem, CircuitPlanItem,
    ],
    Field(discriminator="type"),
]
ITEM_TYPES = ("Checkbox", "Radio", "Image", "Freetext", "Signature", "Title", "Description",
              "PlannedLayout", "Datasheets", "ComponentList", "CircuitPlan")
FILLABLE_TYPES = ("Radio", "Checkbox", "Freetext", "Image")
# "PlannedLayout, Datasheets, ComponentList and CircuitPlan items only occur in h360Installation
# checklists." (types.ts:8-9)
INSTALLATION_ONLY_TYPES = ("PlannedLayout", "Datasheets", "ComponentList", "CircuitPlan")
INSTALLATION_ONLY_PARENT = "h360Installation"


class ChecklistSegment(_Strict):  # types.ts:25
    name: str
    textColor: str
    backgroundColor: str
    conditionalAction: Optional[ConditionalAction] = None
    items: list[ChecklistItem]


class ChecklistBlock(_Strict):  # types.ts:15
    name: str
    textColor: str
    backgroundColor: str
    conditionalAction: Optional[ConditionalAction] = None
    segments: list[ChecklistSegment]


class Checklist(_Strict):  # types.ts:5
    name: Optional[str] = None
    type: ChecklistParentType
    blocks: list[ChecklistBlock]


# --- rules from the comments in checklist.types.ts ------------------------------------------
def validate_rules(cl: Checklist) -> list[str]:
    """Rules the .ts comments state but the type system cannot express. Returns error messages."""
    errors: list[str] = []
    seen_items: dict[str, tuple[int, int, int]] = {}
    items_by_id: dict[str, object] = {}

    # Unique item ids (types.ts:52 "Unique within the checklist")
    for bi, block in enumerate(cl.blocks):
        for si, seg in enumerate(block.segments):
            for ii, item in enumerate(seg.items):
                if item.id in seen_items:
                    errors.append(f"Item id {item.id} is used more than once.")
                seen_items[item.id] = (bi, si, ii)
                items_by_id[item.id] = item
                if item.type in INSTALLATION_ONLY_TYPES and cl.type != INSTALLATION_ONLY_PARENT:
                    errors.append(
                        f"Item {item.id} is a {item.type} item, which only occurs in "
                        f"{INSTALLATION_ONLY_PARENT} checklists (this one is {cl.type})."
                    )

    def check_condition(ca: ConditionalAction, where: str, ok_position) -> None:
        ref = ca.condition.itemId
        target = items_by_id.get(ref)
        if target is None:
            errors.append(f"{where}: condition refers to unknown item {ref}.")
            return
        if getattr(target, "type", None) not in ("Checkbox", "Radio"):  # types.ts:71
            errors.append(f"{where}: condition must refer to a Checkbox or Radio item.")
        part_ids = {p.id for p in getattr(target, "parts", [])}
        if ca.condition.partId not in part_ids:  # types.ts:73
            errors.append(f"{where}: condition part {ca.condition.partId} is not a part of item {ref}.")
        if not ok_position(seen_items[ref]):
            errors.append(f"{where}: condition refers to an item that does not come earlier, as required.")

    for bi, block in enumerate(cl.blocks):
        if block.conditionalAction:  # types.ts:19 "May only reference an item in an earlier block"
            check_condition(block.conditionalAction, f"Block {bi + 1} '{block.name}'", lambda p, bi=bi: p[0] < bi)
        for si, seg in enumerate(block.segments):
            if seg.conditionalAction:  # types.ts:29 "an earlier segment of the same block"
                check_condition(seg.conditionalAction, f"Segment '{seg.name}'",
                                lambda p, bi=bi, si=si: p[0] == bi and p[1] < si)
            for ii, item in enumerate(seg.items):
                if item.conditionalAction:  # types.ts:55 "an earlier item of the same segment"
                    check_condition(item.conditionalAction, f"Item {item.id}",
                                    lambda p, bi=bi, si=si, ii=ii: p[0] == bi and p[1] == si and p[2] < ii)
    return errors


def parse_checklist(data: dict) -> tuple[Optional[Checklist], list[str]]:
    """Validate raw JSON against the contract. Returns (checklist, errors)."""
    try:
        cl = Checklist.model_validate(data)
    except Exception as exc:  # pydantic.ValidationError
        lines = []
        for err in getattr(exc, "errors", lambda: [])()[:12]:
            loc = ".".join(str(x) for x in err.get("loc", []))
            lines.append(f"{loc}: {err.get('msg')}")
        return None, lines or [str(exc)]
    errors = validate_rules(cl)
    return (cl if not errors else None), errors
