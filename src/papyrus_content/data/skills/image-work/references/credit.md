# Crediting a picture you bring in

Part of the image-work skill (`papyrus skills show image-work`). Read it when you add a candidate with `papyrus images candidates create`.

- A picture that is the publication's own, such as a figure drawn in its design system, carries no credit: give `--ours`.
- Every other picture is credited: `--credit` with the words a reader sees, and `--licence` and `--source-url` when you have them.
- A picture from a web address (`--url`) always needs `--credit`, and the address is recorded as its source, so `--ours` and `--source-url` do not go with it.
- What you say about a picture is recorded; the stored bytes are what is judged. A file that does not decode, or is outside the size limits, is deleted and nothing is recorded.
- Quote the receipt `papyrus images style resolve` returned with `--guidance` when you add or apply the picture; without it the answer warns `guidance-not-read`, and a site that sets `requireGuidanceReceipt` refuses it.
- An approval is never a credit. When a person approves a cover, it is recorded as metadata on the Story, never shown to a reader.
