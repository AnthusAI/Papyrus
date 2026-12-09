/**
 * The one place Caducus is pinned for the Lambdas. Caducus is pinned exactly, beside `papyrus_content`: a package change is a Caducus release, then a Papyrus release.
 * Two functions carry it: the notifications functions, which send, and the announcements function, which reports what the sender can do (`announcementsXStatus`
 * reads `THREAD_SUPPORTED` from the Caducus installed in the function that answers, so that function must have the sender's own pin: PPY-dc0ae8).
 */
export const CADUCUS_REQUIREMENT = "caducus[notify]==0.7.0";
