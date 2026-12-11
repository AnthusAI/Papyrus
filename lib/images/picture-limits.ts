// How large a Story picture may be: the one number for the newsroom's Insert image, the example-picture upload, the upload function's candidate pictures and
// (through src/papyrus_content/picture_limits.py, which src/papyrus_content/picture_limits_test.py keeps equal to this file) the command line and every image operation.
//
// Why 10 MB (PPY-99b0d1, measured 2026-12-11 with the renditions function's own code, Pillow 11.3, peak resident memory; that function has 3,008 MB and 300 seconds):
// - What costs memory is the decoded picture, not the file: about 18 MB of peak memory for each megapixel, whatever the file size.
// - A noisy JPEG of 12.7 MB held 24 megapixels and peaked at 903 MB in 15 seconds; one of 6.4 MB held 12 megapixels and peaked at 502 MB. So 10 MB of a real photograph decodes to
//   about 20 megapixels and about 750 MB, a quarter of the function's memory.
// - A flat-colour PNG of 0.3 MB held 90 megapixels and peaked at 1,613 MB in 13 seconds, so bytes alone do not bound the memory; the pixels are capped too, at 100 megapixels
//   (about 1.8 GB, leaving the function more than a third spare).
// - WebP, one of the formats the renditions are written in, cannot hold a side over 16,383 pixels.
// The byte limit stays at 10 MB because that already covers every picture the measurement found useful, and the editor's browser upload has always stopped there.
export const MAX_PICTURE_BYTES = 10 * 1024 * 1024;
export const MAX_PICTURE_PIXELS = 100_000_000;
export const MAX_PICTURE_SIDE = 16_383;
