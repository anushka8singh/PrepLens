import time
from collections.abc import Callable
from threading import Lock

from app.core.config import get_settings


class LoginLimiter:
    """Counts failed logins for each username.

    It lives in memory: enough for our single server, but a restart clears it.
    Unknown usernames count too, so the limit does not show which ones exist.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = Lock()
        self._attempts: dict[str, list[float]] = {}

    def start(self, username: str) -> bool:
        """Count an attempt. False means the user has to wait.

        Called before the password check, so many logins sent at the same moment
        cannot slip past the limit.
        """
        settings = get_settings()
        now = self._clock()
        with self._lock:
            self._forget_before(now - settings.login_window_minutes * 60)
            attempts = self._attempts.setdefault(username, [])
            if len(attempts) >= settings.login_max_failures:
                return False
            attempts.append(now)
            return True

    def succeeded(self, username: str) -> None:
        with self._lock:
            self._attempts.pop(username, None)

    def clear(self) -> None:
        with self._lock:
            self._attempts.clear()

    def _forget_before(self, oldest: float) -> None:
        for username, attempts in list(self._attempts.items()):
            recent = [moment for moment in attempts if moment > oldest]
            if recent:
                self._attempts[username] = recent
            else:
                del self._attempts[username]


login_limiter = LoginLimiter()
