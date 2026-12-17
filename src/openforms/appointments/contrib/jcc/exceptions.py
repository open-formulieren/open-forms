from ...exceptions import AppointmentException, NoServiceConfiguredException


class NoJCCServiceConfigured(NoServiceConfiguredException):
    pass


class JCCError(AppointmentException):
    pass


class GracefulJCCError(JCCError):
    """
    Raise when the program execution can continue with a fallback error.
    """
