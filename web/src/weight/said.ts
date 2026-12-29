import { ask } from "../api/client";

/** What `open_maker/made` knows of the weight of a version. */
export interface Weights {
  /** The version for which somebody said the materials. `null`: nobody has. */
  version: number | null;
  /** Of each part of the design, as it is drawn, in the program's own millimetres. */
  parts: { grams: number; centre: number[] | null }[];
  materials: { material: string; grams: number }[];
  /** So many grams rest on something that nobody was sure of. */
  assumed: number;
  missing: { name: string; count: number }[];
  /** There may be more names than are listed. */
  missing_names: number;
}

/** Not remembered: an AI may have said it anew. */
export const weightsOf = (revision: string) => ask<Weights>(`/api/designs/${revision}/weight`);
