class MailFlowError(Exception):
    """Base class. `status` is the HTTP status the API layer maps it to."""

    status = 400


class ValidationError(MailFlowError):
    status = 422


class NotFoundError(MailFlowError):
    status = 404


class DuplicateError(MailFlowError):
    status = 409


class ConflictError(MailFlowError):
    status = 409


class PermissionDenied(MailFlowError):
    status = 403


class AuthenticationError(MailFlowError):
    status = 401


class SendNotAttempted(MailFlowError):
    """The sender guarantees nothing left the system, so a retry is safe."""

    status = 502


class SendUncertain(MailFlowError):
    """Delivery state is unknown. Never retried automatically."""

    status = 502


class ProviderError(MailFlowError):
    status = 502
