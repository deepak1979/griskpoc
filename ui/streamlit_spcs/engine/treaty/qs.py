import numpy as np
import pandas as pd


def apply_qs(plt: pd.DataFrame, share: float, per_occ_cap: float | None = None) -> pd.DataFrame:
    """Quota share: ceded = share * loss, optionally capped per occurrence
    (guide step 9: 'optional per-occurrence cap'). Stateless - needs no
    ordering within the year."""
    out = plt.copy()
    ceded = out["loss_amount"] * float(share)
    if per_occ_cap is not None and not pd.isna(per_occ_cap):
        ceded = np.minimum(ceded, float(per_occ_cap))
    out["recovery"] = ceded
    return out[["year_id", "event_id", "event_seq", "recovery"]]
