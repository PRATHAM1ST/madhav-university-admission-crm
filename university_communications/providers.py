"""Local transport for Exotel-shaped commands."""
from dataclasses import dataclass
from typing import Protocol
from university_communications.exotel import Request


@dataclass(frozen=True)
class DispatchResult:
    state: str
    provider_object_id: str | None
    reason: str = ""


class Provider(Protocol):
    def dispatch(self, request: Request, scenario: str) -> DispatchResult: ...


class DummyProvider:
    """Deterministic, network-free simulator; acceptance is separate from delivery."""
    def dispatch(self, request, scenario):
        if scenario == "Rejected":
            return DispatchResult("Failed", None, "Simulated provider rejection. Nothing was sent.")
        if scenario == "Timeout":
            return DispatchResult("Unknown", None, "Simulated timeout after submission. Await reconciliation; do not resend.")
        return DispatchResult("Accepted", "dummy-" + request.correlation)


def get_provider(account):
    if account.provider != "Dummy":
        raise ValueError("Live providers are not implemented. Only Dummy is allowed.")
    return DummyProvider()
