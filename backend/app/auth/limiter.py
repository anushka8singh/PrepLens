import time
from collections.abc import Callable, Hashable, Mapping
from threading import Lock

from app.core.config import get_settings


class _Limiter:
    """Counts attempts for some keys over the last minutes.

    It lives in memory: enough for our single server, but a restart clears it.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = Lock()
        self._attempts: dict[Hashable, list[float]] = {}

    def clear(self) -> None:
        with self._lock:
            self._attempts.clear()

    def _count(self, limits: Mapping[Hashable, int], window_minutes: int) -> bool:
        """Count one attempt for every key. If one is at its limit, count nothing.

        Checking and counting in one step stops many requests sent at the same
        moment from slipping past the limit.
        """
        now = self._clock()
        with self._lock:
            self._forget_before(now - window_minutes * 60)
            if any(len(self._attempts.get(key, ())) >= n for key, n in limits.items()):
                return False
            for key in limits:
                self._attempts.setdefault(key, []).append(now)
            return True

    def _forget_before(self, oldest: float) -> None:
        for key, attempts in list(self._attempts.items()):
            recent = [moment for moment in attempts if moment > oldest]
            if recent:
                self._attempts[key] = recent
            else:
                del self._attempts[key]


class LoginLimiter(_Limiter):
    """Counts failed logins.

    The low limit is for a username and an IP address together, so one stranger
    cannot lock the real user out. The high limit is for the username from all
    addresses. Unknown usernames count too, so the limits do not show which exist.
    """

    def start(self, username: str, ip: str) -> bool:
        """Call before the password check. False means the user has to wait."""
        settings = get_settings()
        limits = {
            (username, ip): settings.login_max_failures,
            username: settings.login_max_failures_per_username,
        }
        return self._count(limits, settings.login_window_minutes)

    def succeeded(self, username: str, ip: str) -> None:
        """Forget the failures from this address, but not those of others."""
        with self._lock:
            own = self._attempts.pop((username, ip), [])
            everyone = self._attempts.get(username, [])
            for moment in own:
                if moment in everyone:
                    everyone.remove(moment)


class SignupLimiter(_Limiter):
    """Counts new accounts for each IP address."""

    def start(self, ip: str) -> bool:
        settings = get_settings()
        return self._count({ip: settings.signups_per_ip}, settings.signup_window_minutes)

    def failed(self, ip: str) -> None:
        """No account was made, for example because the username is taken."""
        with self._lock:
            if self._attempts.get(ip):
                self._attempts[ip].pop()


class ResetLimiter(_Limiter):
    """Counts requested reset emails, so nobody can flood an inbox.

    Unknown emails count too, so the limit does not show which exist.
    """

    def start(self, email: str, ip: str) -> bool:
        settings = get_settings()
        limits = {
            ("email", email): settings.resets_per_email,
            ("ip", ip): settings.resets_per_ip,
        }
        return self._count(limits, settings.reset_window_minutes)


login_limiter = LoginLimiter()
signup_limiter = SignupLimiter()
reset_limiter = ResetLimiter()
