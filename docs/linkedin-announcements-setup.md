# LinkedIn announcements: setup

Papyrus announces new Stories on LinkedIn as the site's company page. The channel is off on every site until the owner switches it on, and nothing is posted before then.

## What the owner does once

1. At linkedin.com/developers create an app tied to the company page. Use a new app with no other products added, because the Community Management API must be the app's only product.
2. Request the Community Management API product and fill in LinkedIn's form. Approval takes as long as LinkedIn takes; the Development tier is enough to start.
3. Find the page's numeric id: the number in `linkedin.com/company/<number>/admin`.
4. Save the keys. The secret is never a flag: it is asked for hidden, read from `PAPYRUS_LINKEDIN_CLIENT_SECRET`, or piped in.

   ```
   papyrus announcements save-linkedin-app-keys --client-id ID
   papyrus announcements linkedin author --author-type organization --author-id 5515715
   papyrus announcements linkedin connect
   ```

5. `linkedin connect` prints the address to open (signed in to LinkedIn as the page's admin), the redirect address to register exactly as printed in the app's Auth settings, and a state. After approving, finish with:

   ```
   papyrus announcements linkedin complete --code CODE --state STATE --redirect-uri URL
   ```

6. `papyrus announcements linkedin show` shows the connection, the permissions granted and the days of access left.

## Switching it on

LinkedIn has its own mode, off until chosen: `papyrus announcements linkedin mode --mode dry_run` drafts and checks LinkedIn posts for the Stories the site's rules select (the same rules as X) and sends nothing; review them as Deliveries on the channel `linkedin`. `--mode on` is refused while LinkedIn is not connected or the site has no LinkedIn sender installed (the notifications plugin's LinkedIn queue), and says which; once on, only Stories published from then on are announced, never the backlog, and each post goes out once through Caducus's `linkedin` channel as the company page. Running out of LinkedIn access pauses only LinkedIn, never X.

## Renewal

LinkedIn access lasts 60 days and only approved partners receive a refresh token. `linkedin show` warns ten days before the access ends; sign in again with `linkedin connect`. If it runs out, announcements pause as disconnected and nothing is lost.

## A member instead of a page

`linkedin author --author-type person` posts as the member who signs in (scope `w_member_social`). The page is the default.
