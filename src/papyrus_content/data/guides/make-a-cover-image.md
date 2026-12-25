# Make a cover image

Make pictures for a Story from a brief, look at them, pick one and put it on the Story. Every step works over the connector with only the person's sign-in. Generating answers at once with the round id and its pictures running: on the hosted tools the site's background runner makes them (it holds the publication's key and has the time), at a command line your own machine does, and either way the round ends with every picture ready or failed with a reason, never left running. Applying runs on the site too.

Check the site can make pictures, then preview what would be asked and what it would cost. Nothing is made or spent by these two:

```
papyrus images capabilities show
papyrus images prompt preview --story story-1 --use cover --brief "A locked filing cabinet with one drawer ajar"
```

Generate the round, then read it until `done` is true (a picture that could not be made says why and costs nothing unless it says it may have been charged), and look at one. Every refusal (no approved model, spending not approved, a ceiling, the style's rules) comes back at once, before anything is made. `--request-id` is your own id: asking again with the same id gives the first round back and charges nothing more:

```
papyrus images generate --story story-1 --use cover --brief "A locked filing cabinet with one drawer ajar"
papyrus images candidates list round-1
papyrus images candidates show candidate-1
```

`candidates show` prints a preview address that works for a short time. Record the pick with a reason (it changes no Story), then apply it. `--version-id` is the Story's current version-id from `stories show`; `--alt` describes what the picture shows and must not repeat the brief:

```
papyrus images candidates select candidate-1 --reason "Calmest of the four"
papyrus images apply candidate-1 --story story-1 --use cover --alt "A filing cabinet with one drawer open" --version-id v-3
```

Apply copies the picture and its dark twin into the site's media and saves the Story's next draft version in one step; a stale `--version-id` changes nothing. It never publishes. Without `--reviewed` the picture stays unreviewed. Reject what you do not want:

```
papyrus images candidates discard --round round-1 --reason "Kept the placeholder"
```
