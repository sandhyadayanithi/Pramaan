from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict


@dataclass
class RawConfiguration:
    device_id: str
    vendor: str
    raw_text: str
    collected_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "device_id": self.device_id,
            "vendor": self.vendor,
            "raw_text": self.raw_text,
            "collected_at": self.collected_at,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RawConfiguration":
        return cls(
            device_id=data["device_id"],
            vendor=data["vendor"],
            raw_text=data["raw_text"],
            collected_at=data.get(
                "collected_at", datetime.now(timezone.utc).isoformat()
            ),
            metadata=data.get("metadata", {}),
        )


class BaseCollector(ABC):
    """Abstract base class for vendor-specific configuration collectors."""

    @abstractmethod
    def collect(self, device: Any) -> RawConfiguration:
        """Connect to actual device or mock system, retrieve raw configuration, and return RawConfiguration."""
        pass
