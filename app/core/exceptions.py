"""Application-specific exception hierarchy."""


class AppError(Exception):
    """Base class for expected application errors."""


class ConfigurationError(AppError):
    """Raised when required runtime configuration is invalid."""


class UserNotSubscribedError(AppError):
    """Raised when a user has not joined the required channel."""


class SubscriptionVerificationError(AppError):
    """Raised when Telegram cannot authoritatively verify membership."""


class BroadcastError(AppError):
    """Raised when a broadcast cannot be created or delivered."""
