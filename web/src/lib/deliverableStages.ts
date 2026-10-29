import type { DeliverableKind } from "../types";

/** The stage each deliverable kind flows into in the default linear flow. */
const NEXT_STAGE: Record<DeliverableKind, string> = {
  RTL_REVISION: "DV",
  HDL_REVISION: "DV",
  DV_RESULT: "SYNTHESIS",
  SYNTHESIS_RESULT: "DFT",
  DFT_RESULT: "STA",
  STA_RESULT: "PNR",
  PNR_RESULT: "SIGNOFF",
};

export function nextStage(kind: DeliverableKind): string {
  return NEXT_STAGE[kind];
}
