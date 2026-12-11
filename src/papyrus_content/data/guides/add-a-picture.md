# Add a picture

Bring a picture you already have (a file, a drawn figure, an address you put the bytes to yourself) in as a candidate for a Story, with its dark twin and its credit. You need only to be signed in as an editor or admin of the site: no AWS credentials, and nothing is written to the site's media. The candidate waits in private storage until it is applied to a Story.

The stored bytes decide, not what you say about them. The type is read from the first bytes (PNG, JPEG, GIF, WebP, AVIF or SVG), the picture must decode and stay within 10 MB and 100 million pixels, and a dark twin must have the light picture's shape within 0.5%. A file that fails is deleted and no candidate is recorded. The same picture brought in twice is one file and one candidate.

## From a file on this machine (command line)

One command does the upload address, the upload and the candidate. `--dark-file` is the same picture for dark mode. `--ours` says the picture is ours; for anyone else's, give `--credit` (and `--licence` and `--source-url` when you have them) instead:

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

Render the figure first (`papyrus figures render`, which writes the light and the dark picture), then record it. `figure.json` holds the acceptance fields `audience`, `shows` and `complements`, and optionally `approvedBy`. The image type must allow the figure system as a source. A figure is ours, so it carries no credit:

```
papyrus images candidates create --story story-1 --image-type cover-diagram --file figure.png --dark-file figure.dark.png --figure figure.json
```

## Read it back

`papyrus images candidates show CANDIDATE` prints the candidate with who added it, through what (cli or mcp), which agent, when, the SHA-256 of each file, the source address, the credit and licence, and whether it is ours, and a short-lived preview address of the picture and of its dark twin. Putting it on a Story is `images apply`; see `papyrus guide make-a-cover-image`.
