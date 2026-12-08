"""One module per command group of the papyrus grammar; each exports GROUP and VERBS. A new group is a new file and one line in command_registry."""


def tolerant(render):
    """A text renderer that falls back to the JSON of the result when the result is not the shape it expects (a handler that returned something else)."""
    def wrapped(result, arguments):
        import json

        try:
            return render(result, arguments)
        except (KeyError, TypeError, AttributeError):
            return json.dumps(result, indent=2, ensure_ascii=False, default=str).splitlines()

    wrapped.__name__ = render.__name__
    return wrapped
