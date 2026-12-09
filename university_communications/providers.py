"""No HTTP clients or live adapters belong in this initial release."""
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class DispatchResult:
    state: str
    provider_object_id: str | None
    reason: str = ""


class Provider(Protocol):
    def dispatch(self, *, command_id: str, channel: str, scenario: str) -> DispatchResult: ...


class DummyProvider:
    """Deterministic, network-free simulator; acceptance is separate from delivery."""
    def dispatch(self, *, command_id, channel, scenario):
        if scenario == "Rejected":
            return DispatchResult("Failed", None, "Simulated provider rejection. Nothing was sent.")
        if scenario == "Timeout":
            return DispatchResult("Unknown", None, "Simulated timeout after submission. Await reconciliation; do not resend.")
        return DispatchResult("Accepted", "dummy-" + command_id)


def get_provider(account):
    if account.provider != "Dummy":
        raise ValueError("Live providers are not implemented. Only Dummy is allowed.")
    return DummyProvider()
