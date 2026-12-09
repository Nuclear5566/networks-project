"""Exceptions shared by the database and messaging packages."""


class MessagingError(Exception):
    """Base class for every error raised by the messaging engine."""


class ValidationError(MessagingError, ValueError):
    """A message, username, password or group definition is malformed."""


class UserExistsError(MessagingError):
    """Registration attempted with a username that is already taken."""


class UnknownUserError(MessagingError):
    """Sender, recipient or group member does not exist."""


class UnknownGroupError(MessagingError):
    """The group_id does not exist."""


class NotGroupMemberError(MessagingError):
    """The sender is not a member of the group they are posting to."""
