# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Error that is meant for the user."""


class UserError(Exception):
    """Something the user can understand and act on. The text is German and shown as it is."""


class NothingChangedError(UserError):
    """A job ended before it changed anything, for example to ask the user first."""
