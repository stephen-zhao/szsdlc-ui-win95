"""Errors shown to a person, with a message fit to show."""


class ProjectError(ValueError):
    """A location that cannot be opened as a project, and what to do about it when that is known."""

    def __init__(self, message: str, fix: str | None = None, *, refusal: dict | None = None):
        super().__init__(message)
        self.fix = fix
        #: szsdlc's refusal as data, when that is what kept the project from opening.
        self.refusal = refusal


class UnsentChanges(ProjectError):
    """Refreshing would replace the copy's unsent changes."""
