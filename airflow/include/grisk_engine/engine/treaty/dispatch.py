import pandas as pd

from .qs import apply_qs
from .xl import apply_xl_with_reinstatements
from .agg import apply_agg


class UnknownTreatyTypeError(Exception):
    pass


def apply_treaty(plt: pd.DataFrame, treaty: pd.Series) -> pd.DataFrame:
    """Dispatch to the right treaty-type implementation using a row shaped
    like src/synth/treaties.py's generate_treaties() output."""
    treaty_type = treaty["type"]

    if treaty_type == "QS":
        return apply_qs(plt, share=treaty["share"], per_occ_cap=treaty.get("per_occ_cap"))

    if treaty_type == "XL":
        return apply_xl_with_reinstatements(
            plt,
            retention=treaty["retention"],
            limit=treaty["limit"],
            num_reinstatements=int(treaty["num_reinstatements"]),
            reinstatement_rate=treaty["reinstatement_rate"],
            premium=treaty["premium"],
        )

    if treaty_type == "AGG":
        return apply_agg(plt, annual_retention=treaty["annual_retention"], annual_limit=treaty["annual_limit"])

    raise UnknownTreatyTypeError(f"unknown treaty type: {treaty_type}")
