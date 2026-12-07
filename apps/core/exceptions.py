class DomainError(Exception):
    """A business-rule violation raised by service functions (rendered as 400 by web and API layers)."""

    code = "domain_error"

    def __init__(self, message, code=None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code


class TransitionError(DomainError):
    code = "invalid_transition"


class AuthorizationError(DomainError):
    code = "forbidden"
