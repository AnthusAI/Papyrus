export const PLACEHOLDER_IMAGE_TAG = "placeholder";

const IMAGE_TAG_PATTERN = /^[0-9a-f]{12}-p(\d+)\.(\d+)\.(\d+)$/;

function versionParts(version: string): [number, number, number] {
  const match = /^(\d+)\.(\d+)\.(\d+)$/.exec(version);
  if (!match) {
    throw new Error(`"${version}" is not a Papyrus release version like 6.63.1`);
  }
  return [Number(match[1]), Number(match[2]), Number(match[3])];
}

function isAtLeast(version: [number, number, number], minimum: [number, number, number]): boolean {
  for (let position = 0; position < 3; position += 1) {
    if (version[position] !== minimum[position]) {
      return version[position] > minimum[position];
    }
  }
  return true;
}

/**
 * The state machine runs the Papyrus command of the commit it is deployed from, inside whatever image the tag names. An image
 * tag therefore names the Papyrus release inside it (`<git sha>-p<release>`, made by infra/knowledge-run/build_image.sh, which
 * only builds an image whose command line has the stage command), and a deploy refuses a release older than the contract's.
 */
export function assertImageTagMeetsContract(imageTag: string, minimumPapyrusVersion: string): void {
  if (imageTag === PLACEHOLDER_IMAGE_TAG) {
    return;
  }
  const match = IMAGE_TAG_PATTERN.exec(imageTag);
  if (!match) {
    throw new Error(
      `Image tag "${imageTag}" does not name its Papyrus release. Build the image with infra/knowledge-run/build_image.sh, which tags it <git sha>-p<release>. ` +
        "An image built before that cannot be trusted to have the command the state machine runs.",
    );
  }
  const imageVersion: [number, number, number] = [Number(match[1]), Number(match[2]), Number(match[3])];
  if (!isAtLeast(imageVersion, versionParts(minimumPapyrusVersion))) {
    throw new Error(
      `Image tag "${imageTag}" carries Papyrus ${imageVersion.join(".")}, older than ${minimumPapyrusVersion}, the oldest release whose command line has the commands the state machine runs.`,
    );
  }
}
