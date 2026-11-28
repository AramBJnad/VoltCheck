/**
 * A checklist template as configured in Reonic's settings: blocks contain segments, segments contain items,
 * and Checkbox, Radio and Image items contain parts. Every array is in display order.
 */
export type Checklist = {
  // The name the checklist was given in the settings; omitted when nobody named it
  name?: string;
  // The project stage the checklist is filled out in. PlannedLayout, Datasheets, ComponentList and
  // CircuitPlan items only occur in h360Installation checklists.
  type: ChecklistParentType;
  blocks: ChecklistBlock[];
};

/** A top-level section of a checklist. */
export type ChecklistBlock = {
  name: string;
  textColor: string;
  backgroundColor: string;
  // May only reference an item in an earlier block
  conditionalAction?: ConditionalAction;
  segments: ChecklistSegment[];
};

/** A group of items. A segment is completed as a whole, once all of its required tasks are done. */
export type ChecklistSegment = {
  name: string;
  textColor: string;
  backgroundColor: string;
  // May only reference an item in an earlier segment of the same block
  conditionalAction?: ConditionalAction;
  items: ChecklistItem[];
};

/** A single element of a segment, discriminated by `type`. */
export type ChecklistItem =
  | CheckboxItem
  | RadioItem
  | ImageItem
  | FreetextItem
  | SignatureItem
  | TitleItem
  | DescriptionItem
  | PlannedLayoutItem
  | DatasheetsItem
  | ComponentListItem
  | CircuitPlanItem;

export type ChecklistItemType = ChecklistItem["type"];

/** What every item has. */
type ItemBase<Type extends string> = {
  // Unique within the checklist; conditions reference items by it
  id: string;
  type: Type;
  // On an item, may only reference an earlier item of the same segment
  conditionalAction?: ConditionalAction;
};

/**
 * Shows or hides a block, segment or item depending on an answer given earlier in the checklist. A hidden
 * block hides its segments and items, a hidden segment its items; hidden elements are not filled out.
 */
export type ConditionalAction = {
  // show: hidden unless the condition holds. hide: hidden while the condition holds.
  action: "show" | "hide";
  condition: {
    // Holds when the part's filled state equals `filled`: a Checkbox or Radio part is filled when checked, an
    // Image part when it has an upload. The parts of a hidden item count as not filled.
    type: "partFilled";
    filled: boolean;
    // A Checkbox or Radio item
    itemId: string;
    // One of that item's parts
    partId: string;
  };
};

// --- items with something to fill out

/** Checkboxes ticked off independently. Every checkbox is a task of its own. */
export type CheckboxItem = ItemBase<"Checkbox"> & {
  title: string;
  description: string;
  parts: CheckboxPart[];
};

export type CheckboxPart = {
  id: string;
  text: string;
  // Must be checked, or marked not applicable, before the segment can be completed
  required: boolean;
};

/** A single-choice question: one option is selected. The item as a whole is one task. */
export type RadioItem = ItemBase<"Radio"> & {
  title: string;
  description: string;
  // An option must be selected, or the item marked not applicable, before the segment can be completed
  required: boolean;
  // Presentation only: the options show as a dropdown instead of radio buttons
  isDropdown: boolean;
  parts: RadioPart[];
};

export type RadioPart = {
  id: string;
  text: string;
};

/** Upload slots for photos, PDFs or videos. Every slot is a task of its own. */
export type ImageItem = ItemBase<"Image"> & {
  title: string;
  description: string;
  parts: ImagePart[];
};

export type ImagePart = {
  id: string;
  // What to upload, e.g. "Meter cabinet, door open"
  title: string;
  description: string;
  // Needs at least one upload, or to be marked not applicable, before the segment can be completed
  required: boolean;
  // The most files the slot takes, 1 to 50
  maxAttachments: number;
  allowedAttachmentType: AllowedAttachmentType;
};

/** An open text answer, as Markdown. The item as a whole is one task. */
export type FreetextItem = ItemBase<"Freetext"> & {
  title: string;
  // Markdown
  description: string;
  // A non-empty text, or marking the item not applicable, is needed before the segment can be completed
  required: boolean;
  // Height of the text area in lines
  rows: number;
  // Expects a short answer, shown as a single-line input
  isSingleLine: boolean;
};

/** A signature, given by a person on the device. Never derived from collected data. */
export type SignatureItem = ItemBase<"Signature"> & {
  title: string;
  description: string;
  required: boolean;
  // Signing completes and locks the segment
  locksSegment: boolean;
  // User: the logged-in employee. Customer: the customer. Other: anyone, whose name is entered when signing.
  signingPersonType: "User" | "Customer" | "Other";
};

// --- display-only items: nothing to fill out

/** A heading. */
export type TitleItem = ItemBase<"Title"> & {
  title: string;
};

/** Explanatory text or instructions for whoever fills out the checklist. */
export type DescriptionItem = ItemBase<"Description"> & {
  title: string;
  description: string;
};

/** Shows the project's planned roof layout. */
export type PlannedLayoutItem = ItemBase<"PlannedLayout"> & {
  title: string;
  // The layers to draw
  itemsToShow: SolarOptionComponentDrawType[];
};

/** Shows the documents of the project's planned components. */
export type DatasheetsItem = ItemBase<"Datasheets"> & {
  title: string;
  datasheetItemsToShow: SolarComponentType[];
  warrantyItemsToShow: SolarComponentType[];
  instructionItemsToShow: SolarComponentType[];
};

/** Lists the project's planned components. */
export type ComponentListItem = ItemBase<"ComponentList"> & {
  title: string;
  // The component types to list
  itemsToShow: SolarComponentType[];
};

/** Shows the circuit diagram of the planned electrical installation. */
export type CircuitPlanItem = ItemBase<"CircuitPlan"> & {
  title: string;
};

// --- enums

export type ChecklistParentType =
  | "h360Request"
  | "h360Offer"
  | "h360Installation"
  | "b360Request"
  | "b360Offer"
  | "b360Installation"
  | "electricalRequest"
  | "electricalOffer"
  | "electricalInstallation";

/** Image: images. Pdf: PDFs. Video: videos. All: images, PDFs and videos. Both: images and PDFs (legacy). */
export type AllowedAttachmentType = "Image" | "Pdf" | "Video" | "Both" | "All";

export type SolarComponentType =
  | "Module"
  | "AccessoryToModule"
  | "ModuleFrameConstruction"
  | "Inverter"
  | "AccessoryToInverter"
  | "Microinverter"
  | "Optimizer"
  | "VirtualBattery"
  | "BatteryStorage"
  | "AccessoryToBatteryStorage"
  | "AllInOneEnergyStorageSystem"
  | "Wallbox"
  | "AccessoryToWallbox"
  | "Heatpump"
  | "AirHeatpump"
  | "WarmwaterHeatpump"
  | "AccessoryToHeatpump"
  | "HeatingStorage"
  | "WarmwaterStorage"
  | "HeatingRod"
  | "Radiator"
  | "IndoorUnitAirHeatpump"
  | "ServiceFee"
  | "InstallationFee"
  | "McsMountingSystem"
  | "HeatpumpPipe"
  | "Other";

export type SolarOptionComponentDrawType =
  | "Chimney"
  | "Dormer"
  | "FullDormer"
  | "TriangleLeft"
  | "TriangleRight"
  | "Roof"
  | "CustomBackgroundImage"
  | "PanelArea"
  | "PanelAreaHorizontal"
  | "PanelAreaHorizontalTwoSided"
  | "Measurement"
  | "NoPanelArea"
  | "NoPanelAreaPolygon"
  | "Tree"
  | "Window"
  | "BackgroundImage"
  | "Panel"
  | "HeatPump"
  | "Parcel"
  | "String"
  | "Inverter"
  | "Microinverter";
