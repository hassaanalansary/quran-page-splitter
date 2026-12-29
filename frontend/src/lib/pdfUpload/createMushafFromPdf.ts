import {
  createMushaf,
  createMushafOfStoredPdf,
  type CreateMushafInput,
  type MushafCreateResult,
} from "@/lib/api";

import { hashFile } from "./hashFile";
import { uploadPdf } from "./uploadPdf";

export type UploadStage =
  /** The file is read here, to know whether the server has it already. */
  | { name: "checking" }
  /** `fraction` goes from 0 to 1. Null where it is not known: through the form. */
  | { name: "uploading"; fraction: number | null }
  /** The server checks the file and counts its pages. */
  | { name: "preparing" };

/** From a PDF on this computer to a mushaf. */
export async function createMushafFromPdf(
  input: CreateMushafInput,
  onStage: (stage: UploadStage) => void,
): Promise<MushafCreateResult> {
  onStage({ name: "checking" });
  const sha256 = await hashFile(input.pdf);
  const way =
    sha256 === null
      ? "form"
      : await uploadPdf({ file: input.pdf, sha256, mushafName: input.name }, (fraction) =>
          onStage({ name: "uploading", fraction }),
        );
  if (sha256 === null || way === "form") {
    onStage({ name: "uploading", fraction: null });
    return createMushaf(input);
  }
  onStage({ name: "preparing" });
  return createMushafOfStoredPdf(sha256, input);
}
