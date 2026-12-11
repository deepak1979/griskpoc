import numpy as np
import pandas as pd

PLT_COLUMNS = ["year_id", "event_id", "loss_amount", "event_seq"]
_RAW_COLUMNS = ["year_id", "event_id", "loss_amount", "event_day_of_year", "_event_local_seq"]


class SimulationConfigError(Exception):
    pass


def _event_rng(seed: int, event_id: int) -> np.random.Generator:
    """Independent, order-independent RNG per event: identical whether this
    event is simulated alone, as part of the whole ELT, or as part of any
    other partition - the raw occurrence/severity draws for one event never
    depend on any other event, which is what makes the (expensive) per-event
    simulation step safe to partition/parallelise across workers."""
    return np.random.default_rng(np.random.SeedSequence([int(seed), int(event_id)]))


def _combined_std(mean_loss: float, std_indep: float, std_corr: float) -> float:
    """ASSUMPTION: independent and correlated variance components combine in
    quadrature for a single event's per-occurrence severity distribution.
    Cross-event correlation itself is NOT modelled in this POC (that would
    need a copula / shared-shock approach) - see docs/decisions.md."""
    return float(np.sqrt(std_indep ** 2 + std_corr ** 2))


def _fit_gamma(mean: float, std: float) -> tuple[float, float]:
    if mean <= 0 or std <= 0:
        raise SimulationConfigError(f"gamma fit requires mean>0 and std>0, got mean={mean}, std={std}")
    shape = (mean / std) ** 2
    scale = std ** 2 / mean
    return shape, scale


def _fit_beta(mean: float, std: float, max_exposure: float) -> tuple[float, float]:
    if max_exposure <= 0:
        raise SimulationConfigError("beta fit requires max_exposure > 0")
    m = mean / max_exposure
    v = (std / max_exposure) ** 2
    if not (0 < m < 1):
        raise SimulationConfigError(f"beta fit requires 0 < mean/max_exposure < 1, got {m}")
    common = m * (1 - m) / v - 1
    if common <= 0:
        raise SimulationConfigError(
            "beta fit infeasible: variance too large relative to the bounded mean"
        )
    return m * common, (1 - m) * common


def simulate_event_plt_raw(
    event_row: pd.Series, seed: int, num_years: int, severity_distribution: str = "gamma"
) -> pd.DataFrame:
    """Per-event occurrence draws only - no cross-event ordering yet (that
    needs every event in the year together, see combine_and_sequence).
    Safe to call for any subset of events, in any order, in parallel: see
    _event_rng.
    """
    rng = _event_rng(seed, event_row["event_id"])
    occurrences_per_year = rng.poisson(event_row["annual_rate"], size=num_years)
    std = _combined_std(event_row["mean_loss"], event_row["std_indep"], event_row["std_corr"])

    if severity_distribution == "gamma":
        shape, scale = _fit_gamma(event_row["mean_loss"], std)
    elif severity_distribution == "beta":
        alpha, beta_param = _fit_beta(event_row["mean_loss"], std, event_row["max_exposure"])
    else:
        raise SimulationConfigError(f"unknown severity_distribution: {severity_distribution}")

    rows = []
    for year_idx in range(num_years):
        n = int(occurrences_per_year[year_idx])
        if n == 0:
            continue

        if severity_distribution == "gamma":
            losses = rng.gamma(shape, scale, size=n)
        else:
            losses = rng.beta(alpha, beta_param, size=n) * event_row["max_exposure"]

        # ASSUMPTION (guide open question #1): the client's PLT may carry no
        # event date/order within the year. Here a synthetic day-of-year
        # proxy gives every occurrence (across ALL events) a plausible
        # chronological position, used by combine_and_sequence() to build a
        # single cross-event ordering per year - this has NOT been
        # confirmed by Chubb.
        day_proxy = rng.integers(1, 366, size=n)

        for local_seq, i in enumerate(range(n)):
            rows.append({
                "year_id": year_idx + 1,
                "event_id": event_row["event_id"],
                "loss_amount": float(losses[i]),
                "event_day_of_year": int(day_proxy[i]),
                "_event_local_seq": local_seq,
            })

    if not rows:
        return pd.DataFrame({
            "year_id": pd.array([], dtype="int64"),
            "event_id": pd.array([], dtype="int64"),
            "loss_amount": pd.array([], dtype="float64"),
            "event_day_of_year": pd.array([], dtype="int64"),
            "_event_local_seq": pd.array([], dtype="int64"),
        })
    return pd.DataFrame(rows, columns=_RAW_COLUMNS)


def combine_and_sequence(parts: list[pd.DataFrame]) -> pd.DataFrame:
    """Combine raw per-event draws into the final PLT, assigning a single
    GLOBAL event_seq per year across ALL events (ties broken deterministically
    by event_id then by the event's own local draw order) - this is the one
    step that genuinely needs every event in the year together, analogous to
    a distributed engine's single windowed ORDER BY after a parallel map
    stage."""
    if not parts:
        return pd.DataFrame(columns=PLT_COLUMNS)

    combined = pd.concat(parts, ignore_index=True)
    if combined.empty:
        return pd.DataFrame(columns=PLT_COLUMNS)

    combined = combined.sort_values(
        ["year_id", "event_day_of_year", "event_id", "_event_local_seq"]
    ).reset_index(drop=True)
    combined["event_seq"] = combined.groupby("year_id").cumcount() + 1
    return combined[PLT_COLUMNS]


def simulate_event_plt(
    event_row: pd.Series, seed: int, num_years: int, severity_distribution: str = "gamma"
) -> pd.DataFrame:
    """A single event's final PLT rows, sequenced on its own (event_seq here
    only reflects this event's own occurrences, NOT the cross-event ordering
    used once other events are combined - use simulate_elt_to_plt for the
    real multi-event PLT)."""
    return combine_and_sequence([simulate_event_plt_raw(event_row, seed, num_years, severity_distribution)])


def simulate_elt_to_plt(
    elt: pd.DataFrame, seed: int, num_years: int, severity_distribution: str = "gamma"
) -> pd.DataFrame:
    """Simulate from ELT (not exposure data) - ASSUMPTION, guide open
    question #2, needs client confirmation. The per-event draws
    (simulate_event_plt_raw) can be computed for any partition of events, in
    any order, in parallel; combine_and_sequence() then assigns the single
    cross-event event_seq ordering each year needs."""
    parts = [
        simulate_event_plt_raw(row, seed, num_years, severity_distribution)
        for _, row in elt.iterrows()
    ]
    return combine_and_sequence(parts)
