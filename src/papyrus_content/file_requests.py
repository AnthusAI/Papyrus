"""``files request``: an agent that could not fetch a file says so and asks the person for it (PPY-c08b0b).

It reads nothing and writes nothing: no upload slot is taken until the person picks a file in the app's upload view. The answer names the picture's target and type, which the
view needs, and carries the one line to run on the command line, which is all a host without Apps shows. Pictures and PDFs are accepted today; the other kinds the ticket names
join this same command when they are built."""
from __future__ import annotations

ACCEPTED = ("image", "pdf")
NOT_BUILT = ("text",)


def _errors():
    from . import command_runner

    return command_runner


def accepted_kinds(accept: str) -> list[str]:
    kinds = [word.strip() for word in accept.split(",") if word.strip()]
    if not kinds:
        raise _errors().InvalidArgument("--accept names what you can take: image or pdf.", field="accept")
    for kind in kinds:
        if kind in NOT_BUILT:
            raise _errors().InvalidArgument(f"--accept {kind} is not built yet: only image and pdf are accepted so far.", field="accept")
        if kind not in ACCEPTED:
            raise _errors().InvalidArgument(f"--accept {kind} is not a kind of file. Only image and pdf are accepted so far.", field="accept")
    return list(dict.fromkeys(kinds))


def command_line(target: dict, image_type: str) -> str:
    flag = "--reference" if target["kind"] == "reference" else "--story"
    return (f"papyrus images candidates create {flag} {target['lineageId']} --image-type {image_type} --file <path to the picture> "
            f"--ours (or --credit \"<who made it>\")")


class StaffFileRequests:
    """``files request``, mixed into ``command_runner.StaffReads``."""

    def files_request(self, principal, *, purpose: str, accept: str, imageType: str | None = None, story: str | None = None, reference: str | None = None) -> dict:
        from .staff_visuals import target_of

        kinds = accepted_kinds(accept)
        text = purpose.strip()
        if not text:
            raise _errors().InvalidArgument("--purpose says what the file is for, in a sentence.", field="purpose")
        if kinds == ["pdf"]:
            return self._pdf_request(text, story, reference, imageType)
        if "pdf" in kinds:
            raise _errors().InvalidArgument("Ask for a pdf by itself: --accept pdf, with --reference.", field="accept")
        if not imageType:
            raise _errors().InvalidArgument("--image-type names the picture's image type (images style resolve lists them).", field="imageType")
        target = target_of(story, reference, required=True)
        line = command_line(target, imageType)
        return {"accept": kinds, "upload": {target["kind"]: target["lineageId"], "imageType": imageType, "purpose": text},
                "instruction": f"Ask the person for the picture ({text}). In an app that draws the upload view they drop it there. Otherwise they run, where the file is: {line}"}

    def _pdf_request(self, purpose: str, story: str | None, reference: str | None, imageType: str | None) -> dict:
        if story is not None or imageType is not None or not reference:
            raise _errors().InvalidArgument("A pdf is attached to a Reference: give --reference, and no --story or --image-type.", field="reference")
        line = f"papyrus references attach-pdf {reference} --file <path to the PDF>"
        return {"accept": ["pdf"], "upload": {"reference": reference, "kind": "pdf", "purpose": purpose},
                "instruction": f"Ask the person for the PDF ({purpose}). Where the file is on the person's machine, they run: {line}. An agent that holds the file's bytes puts them to the address "
                               f"from references uploads create {reference} and then runs references attach-pdf {reference} --upload <upload id>; the Reference's text becomes the PDF's full text."}
