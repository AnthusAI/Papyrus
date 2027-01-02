# Add a picture

Bring a picture you already have (a file, a drawn figure, an address you put the bytes to yourself) in as a candidate for a Story, with its dark twin and its credit. You need only to be signed in as an editor or admin of the site: no AWS credentials, and nothing is written to the site's media. The candidate waits in private storage until it is applied to a Story.

The stored bytes decide, not what you say about them. The type is read from the first bytes (PNG, JPEG, GIF, WebP, AVIF or SVG), the picture must decode and stay within 10 MB and 100 million pixels, and a dark twin must have the light picture's shape within 0.5%. A file that fails is deleted and no candidate is recorded. The same picture brought in twice is one file and one candidate.

## From a file on this machine (command line)

One command does the upload address, the upload and the candidate. `--dark-file` is the same picture for dark mode. `--ours` says the picture is ours (bring the same file in again to correct whose it is: what you say last counts); for anyone else's, give `--credit` (and `--licence` and `--source-url` when you have them) instead:

```
papyrus images candidates create --story story-1 --image-type cover-illustration --file cover.png --dark-file cover.dark.png --ours
papyrus images candidates create --story story-1 --image-type cover-photo --file photo.jpg --credit "A. Photographer" --licence "CC BY 4.0" --source-url https://example.org/photo
```

## From a web address (the hosted tools, or the command line)

When all you hold is an address, the site fetches the picture itself. It needs a credit, and the address is recorded as the picture's source, so `--ours` and `--source-url` do not go with it. The address must be https, on a public host (a redirect is checked the same way), the picture at most 10 MB and not an SVG (download an SVG, look at it, and bring it in as a file). `--dark-url` is the dark twin's address. `--dry-run` fetches nothing and says what it would fetch and where the candidate would go:

```
papyrus images candidates create --story story-1 --image-type cover-photo --url https://images.example/a.jpg --credit "Photo: A. Person" --licence "CC BY 4.0"
papyrus images candidates create --story story-1 --image-type cover-photo --url https://images.example/a.jpg --credit "Photo: A. Person" --dry-run
```

`docs/images.md` has the full list of what the fetch refuses.

## From bytes you send yourself (the hosted tools)

The hosted tools never take a file path. Ask for an upload address with the file's name, type, length and SHA-256, PUT the bytes there with the headers the answer lists, then add the candidate with the upload id. The address is good for ten minutes and for exactly that length:

```
papyrus images uploads create --story story-1 --filename cover.png --media-type image/png --bytes 2097152 --sha256 0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a
papyrus images candidates create --story story-1 --image-type cover-illustration --upload picture-upload-... --dark-upload picture-upload-... --ours
```

## A drawn figure

Render the figure first (`papyrus figures render` (command line only), which writes the light and the dark picture), then record it. `figure.json` holds the acceptance fields `audience`, `shows` and `complements`, and optionally `approvedBy`. The image type must allow the figure system as a source. A figure is ours, so it carries no credit:

```
papyrus images candidates create --story story-1 --image-type cover-diagram --file figure.png --dark-file figure.dark.png --figure figure.json
```

## Read it back

`papyrus images candidates show CANDIDATE` prints the candidate with who added it, through what (cli or mcp), which agent, when, the SHA-256 of each file, the source address, the credit and licence, and whether it is ours, and a short-lived preview address of the picture and of its dark twin. Putting it on a Story is the next step.

## Put it on the Story

Look at the preview from `candidates show`, then apply the candidate. `--use` is `cover` or `inline`. `--alt` is required and describes what the picture shows, written by someone who has seen it. `--version-id` is the Story's current version-id from `stories show`: a stale one is refused with `stale_version` and nothing changes. The site copies the picture, and its dark twin, to `media/assets/<story slug>/` (a name that holds other content is numbered `-2`, `-3` and never overwritten), saves the Story's next draft version with the picture's rows, and never publishes. You need only your sign-in, from the command line or the hosted tools:

```
papyrus images apply candidate-1 --story story-1 --use cover --alt "A budget chart" --version-id v-3
papyrus images apply candidate-3 --story story-1 --use inline --alt "The council voting" --version-id v-4
```

A cover sets the Story's `image`, `imageDark`, `imageAlt` and `coverImage`; an inline picture adds an `::image` line to the body, at the end of the first section unless `--after-heading "Heading text"` or `--after-paragraph N` says where. A picture from someone else is applied with its credit (set when it was brought in), our own figure with none, and a site that requires dark figures refuses a figure with no dark twin. The picture's row records where it came from, who brought it in and who applied it, through what, and the site's image review setting; an agent's apply is never `human-verified`.

Changing a Story's picture is applying another candidate: its row records the cover it replaced. To put the earlier one back:

```
papyrus images unapply --story story-1 --media-asset MEDIA-ASSET-ID --reason "Wrong picture" --version-id v-5
```

`--media-asset` is the id the apply answer gave. See also `papyrus guide make-a-cover-image` for pictures made from a brief.
