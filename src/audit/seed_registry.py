class SeedConflictError(Exception):
    pass


class SeedRegistry:
    """Records the canonical random seed per run_id, so a simulation run can
    always be reproduced exactly and audited later (guide glossary: 'Seed
    registry'). In-memory for this POC; wiring to AUDIT.SEED_REGISTRY in
    Snowflake is a small follow-on once a step actually needs to look a
    seed back up across process runs."""

    def __init__(self):
        self._seeds: dict[str, int] = {}

    def register(self, run_id: str, seed: int) -> None:
        existing = self._seeds.get(run_id)
        if existing is not None and existing != seed:
            raise SeedConflictError(
                f"run_id '{run_id}' already registered with seed {existing}, got {seed}"
            )
        self._seeds[run_id] = seed

    def get_seed(self, run_id: str) -> int | None:
        return self._seeds.get(run_id)
