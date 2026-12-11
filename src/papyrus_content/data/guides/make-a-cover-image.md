# Make a cover image

Make pictures for a Story from a brief, look at them, pick one and put it on the Story. Generating runs on the command line, because it uses the image provider's key. Reading rounds, recording a pick and applying a picture work on the hosted tools too: apply runs on the site, so the person needs only their sign-in.

Check the site can make pictures, then preview what would be asked and what it would cost. Nothing is made or spent by these two:

```
papyrus images capabilities show
papyrus images prompt preview --story story-1 --use cover --brief "A locked filing cabinet with one drawer ajar"
```

Generate the round, read it until every picture is done, and look at one:

```
papyrus images generate --story story-1 --use cover --brief "A locked filing cabinet with one drawer ajar"  # (command line only)
papyrus images candidates list round-1
papyrus images candidates show candidate-1
```

`candidates show` prints a preview address that works for a short time. Record the pick with a reason (it changes no Story), then apply it. `--version-id` is the Story's current version-id from `stories show`; `--alt` describes what the picture shows and must not repeat the brief:

```
papyrus images candidates select candidate-1 --reason "Calmest of the four"
papyrus images apply candidate-1 --story story-1 --use cover --alt "A filing cabinet with one drawer open" --version-id v-3
```

Apply copies the picture and its dark twin into the site's media and saves the Story's next draft version in one step; a stale `--version-id` changes nothing. It never publishes. Without `--reviewed` (only a person may say it) the picture stays unreviewed. Reject what you do not want:

```
papyrus images candidates discard --round round-1 --reason "Kept the placeholder"
```
