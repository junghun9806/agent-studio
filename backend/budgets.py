"""One controller-owned budget shared by all branches of an automated run."""
import math
from threading import RLock
import time
from types import MappingProxyType

from .i18n import tr
from .loop import budget_reason
from .openclaw_cli import RuntimeErrorResponse as Problem


DEFAULT_LIMITS = dict(concurrent=2, registrations=4, depth=2, tokens=32000, seconds=600)
MAX_LIMITS = dict(concurrent=4, registrations=32, depth=32, tokens=35000000, seconds=86400)


def validate_limits(limits):
    if not isinstance(limits, dict) or any(
            key not in MAX_LIMITS or type(value) is not int or not 1 <= value <= MAX_LIMITS[key]
            for key, value in limits.items()):
        raise Problem(tr("Invalid automation limits.", "팀 자동화 한도가 잘못되었습니다."), 422)
    return {**DEFAULT_LIMITS, **limits}


def _deny(reason):
    raise Problem(reason + tr(" Use an existing route if available or pause.",
                              " 가능한 기존 경로를 사용하거나 일시 중지하세요."), 409)


class Budget:
    """Reserve before registration and release only after confirmed cleanup."""

    def __init__(self, limits, roots=None, *, clock=time.monotonic):
        self._limits = MappingProxyType(validate_limits(limits))
        self._roots = None if roots is None else frozenset(roots)
        self._lock = RLock()
        self._clock = clock
        self._started = clock()
        self._elapsed = 0
        self._restored = False
        self._active = {}
        self._retired = set()
        self._registrations = self._peak_depth = self._tokens = 0
        self._missing = False

    def restore(self, snapshot):
        """Resume once from a controller checkpoint after confirmed cleanup."""
        with self._lock:
            if self._restored or self._registrations or self._tokens or self._missing:
                raise Problem(tr("Cannot replace an active budget.", "사용 중인 예산은 교체할 수 없습니다."), 409)
            if (not isinstance(snapshot, dict) or snapshot.get("limits") != self._limits
                    or any(type(snapshot.get(k)) is not int or snapshot[k] < 0
                           for k in ("tokens", "registrations", "depth"))
                    or type(snapshot.get("missing_usage")) is not bool
                    or type(snapshot.get("seconds")) not in (int, float)
                    or not 0 <= snapshot["seconds"] < math.inf):
                raise Problem(tr("Invalid automation checkpoint.", "자동화 체크포인트가 잘못되었습니다."), 409)
            self._tokens = snapshot["tokens"]
            self._missing = snapshot["missing_usage"]
            self._registrations = snapshot["registrations"]
            self._peak_depth = snapshot["depth"]
            self._elapsed = snapshot["seconds"]
            self._restored = True

    def _seconds(self):
        return self._elapsed + (self._clock() - self._started)

    def _reason(self):
        return budget_reason(self._limits["seconds"] - self._seconds(),
                             self._limits["tokens"] - self._tokens, self._missing)

    def expired(self):
        with self._lock:
            return bool(self._reason())

    def check(self):
        with self._lock:
            reason = self._reason()
            if reason:
                _deny({
                    "time_limit": tr("Automation time limit reached.", "자동화 시간 한도에 도달했습니다."),
                    "token_limit": tr("Automation token limit reached.", "자동화 토큰 한도에 도달했습니다."),
                    "usage_unavailable": tr("Missing token usage.", "토큰 사용량이 누락되었습니다."),
                }[reason])

    def reserve(self, agent, parent):
        with self._lock:
            self.check()
            if (not isinstance(agent, str) or not agent or not isinstance(parent, str)
                    or not parent or agent == parent or agent in self._active
                    or (self._roots is not None and agent in self._roots)):
                _deny(tr("Invalid or duplicate agent.", "잘못되거나 중복된 에이전트입니다."))
            if parent not in self._active and (parent in self._retired or
                    (self._roots is not None and parent not in self._roots)):
                _deny(tr("Inactive parent agent.", "상위 에이전트가 비활성 상태입니다."))
            depth = self._active.get(parent, 0) + 1
            if depth > self._limits["depth"]:
                _deny(tr("Delegation depth limit reached.", "위임 깊이 한도에 도달했습니다."))
            if len(self._active) >= self._limits["concurrent"]:
                _deny(tr("Concurrent agent limit reached.", "동시 에이전트 한도에 도달했습니다."))
            if self._registrations >= self._limits["registrations"]:
                _deny(tr("Registration limit reached.", "등록 횟수 한도에 도달했습니다."))
            self._active[agent] = depth
            self._registrations += 1
            self._peak_depth = max(self._peak_depth, depth)

    def release(self, agent):
        """Only free capacity. Never refund a registration or reset child depths."""
        with self._lock:
            if self._active.pop(agent, None) is not None:
                self._retired.add(agent)

    def charge(self, tokens):
        """Count even late responses from siblings draining after a stop."""
        with self._lock:
            if type(tokens) is int and tokens > 0:
                self._tokens += tokens
            else:
                self._missing = True

    def account(self, step):
        usage = step.get("usage")
        if not isinstance(usage, dict):
            return self.charge(None)
        total = usage.get("total")
        if (total is None or type(total) is int and total == 0) and all(
                type(usage.get(k)) is int and usage[k] >= 0 for k in ("input", "output")):
            total = usage["input"] + usage["output"]
        self.charge(total)

    def snapshot(self):
        with self._lock:
            return dict(limits=dict(self._limits), concurrent=len(self._active),
                        registrations=self._registrations, depth=self._peak_depth,
                        tokens=self._tokens, missing_usage=self._missing,
                        seconds=self._seconds())
