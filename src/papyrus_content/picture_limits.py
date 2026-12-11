"""How large a Story picture may be: one number for the newsroom's Insert image, the command line, the upload function and every operation that takes a picture.

The mirror of this file for the browser and the upload function is ``lib/images/picture-limits.ts``; ``picture_limits_test.py`` fails when the two differ.

Why 10 MB (PPY-99b0d1, measured 2026-12-11 with the renditions function's own code, ``renditions.build_renditions``, Pillow 11.3, peak resident memory; that
function has 3,008 MB and 300 seconds, ``amplify/publication/renditions-settings.ts``):

* What costs memory is the decoded picture, not the file. Peak memory grew by about 18 MB for each megapixel, whatever the file size.
* A noisy JPEG, the worst case for its size, of 12.7 MB held 24 megapixels and peaked at 903 MB in 15 seconds; one of 6.4 MB held 12 megapixels and peaked at 502 MB. So
  10 MB of a real photograph decodes to about 20 megapixels and about 750 MB, a quarter of the function's memory.
* A flat-colour PNG shows that bytes alone do not bound it: 0.3 MB held 90 megapixels and peaked at 1,613 MB in 13 seconds. A picture the size cap lets in can therefore
  need far more memory than its bytes suggest, so the number of pixels is capped as well: 100 megapixels is about 1.8 GB, which leaves the function more than a third of its
  memory spare.
* WebP, one of the formats the renditions are written in, cannot hold a side over 16,383 pixels; a wider picture made the renditions fail.

The byte limit stays at 10 MB because a file that size already covers every picture the measurement found useful, and the editor's browser upload has always stopped there.
The pixel limits are what keep the renditions function inside its memory.
"""
from __future__ import annotations

MAX_PICTURE_BYTES = 10 * 1024 * 1024
MAX_PICTURE_PIXELS = 100_000_000
MAX_PICTURE_SIDE = 16_383
