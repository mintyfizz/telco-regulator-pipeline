"""
Configuration models for the data generator.

Pydantic enforces types and constraints on configuration objects.
The default configuration is appropriate for the full 5-year synthetic dataset.
"""

from pathlib import Path

from pydantic import BaseModel, Field, field_validator, model_validator

SUPPORTED_DOMAINS: tuple[str, ...] = (
    "subscribers",
    "traffic_voice",
    "traffic_sms",
    "traffic_internet",
    "qos",
    "revenue",
)


class GeneratorConfig(BaseModel):
    """Top-level configuration for a generator run."""

    # Output settings.
    output_dir: Path = Field(default=Path("output"))
    output_format: str = Field(default="csv", pattern="^(csv|parquet|jsonl)$")

    # Time range.
    start_year: int = Field(default=2020, ge=2018, le=2030)
    end_year: int = Field(default=2024, ge=2018, le=2030)
    period: str | None = Field(
        default=None,
        pattern=r"^\d{4}-(0[1-9]|1[0-2])$",
        description="Optional single reporting period in YYYY-MM format.",
    )

    # Determinism.
    random_seed: int | None = Field(default=42)

    # Noise injection — higher values produce noisier data.
    noise_level: float = Field(default=0.05, ge=0.0, le=0.5)

    # Anomaly injection rates.
    qos_gaming_rate: float = Field(default=0.03, ge=0.0, le=0.5)
    submission_error_rate: float = Field(default=0.01, ge=0.0, le=0.5)
    anomaly_rate: float = Field(
        default=0.0,
        ge=0.0,
        le=0.5,
        description="Row-level controlled anomaly rate for suspicious submissions.",
    )

    # Domains to generate (allows partial runs).
    domains: list[str] = Field(default_factory=lambda: list(SUPPORTED_DOMAINS))

    # Operators and regions to include (empty list = all).
    operators: list[str] = Field(default_factory=list)
    regions: list[str] = Field(default_factory=list)

    @field_validator("domains")
    @classmethod
    def _validate_domains(cls, value: list[str]) -> list[str]:
        """Reject empty or unknown domain lists instead of silently generating nothing."""
        if not value:
            raise ValueError("at least one domain must be selected")
        unknown = sorted(set(value) - set(SUPPORTED_DOMAINS))
        if unknown:
            raise ValueError(
                f"unknown domain(s): {', '.join(unknown)}; "
                f"expected any of: {', '.join(SUPPORTED_DOMAINS)}"
            )
        # Preserve the caller's order but drop duplicates.
        return list(dict.fromkeys(value))

    @model_validator(mode="after")
    def _validate_year_range(self) -> "GeneratorConfig":
        """An inverted year range would yield zero periods and an empty run."""
        if self.start_year > self.end_year:
            raise ValueError(
                f"start_year ({self.start_year}) must be <= end_year ({self.end_year})"
            )
        return self


def get_default_config() -> GeneratorConfig:
    """Return the default generator configuration."""
    return GeneratorConfig()
