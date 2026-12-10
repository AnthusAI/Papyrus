# Make a cover image

Make pictures for a Story from a brief, look at them, pick one and put it on the Story. Generating and applying run on the command line, because they use the image provider's key and the site's media storage; reading rounds and recording a pick work on the hosted tools too.

Check the site can make pictures, then preview what would be asked and what it would cost. Nothing is made or spent by these two:

```
papyrus images capabilities show
papyrus images prompt preview --story story-1 --use cover --brief "A locked filing cabinet with one drawer ajar"
```

Generate the round, read it until every picture is done, and look at one:

```
papyrus images generate --story story-1 --use cover --brief "A locked filing cabinet with one drawer ajar"
papyrus images candidates list round-1
papyrus images candidates show candidate-1
```

`show-candidate` prints a preview address that works for a short time. Record the pick with a reason (it changes no Story), then apply it. `--version-id` is the Story's current version-id from `stories show`; `--alt` describes what the picture shows and must not repeat the brief:

```
papyrus images candidates select candidate-1 --reason "Calmest of the four"
papyrus images apply candidate-1 --story story-1 --use cover --alt "A filing cabinet with one drawer open" --version-id v-3
```

Without `--reviewed` (only a person may say it) the picture stays unreviewed and a review request asks a person to look. Reject what you do not want:

```
papyrus images candidates discard --round round-1 --reason "Kept the placeholder"
```
