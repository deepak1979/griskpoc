import numpy as np
import pandas as pd
from snowflake.snowpark import Session
from snowflake.snowpark.functions import udtf, lit
from snowflake.snowpark.types import StructType, StructField, FloatType, IntegerType


_OUTPUT_SCHEMA = StructType([
    StructField("event_id", IntegerType()),
    StructField("event_seq", IntegerType()),
    StructField("recovery", FloatType()),
])


def register_xl_reinstatement_udtf(
    session: Session,
    name: str = "xl_reinstatement_udtf",
    is_permanent: bool = False,
    stage_location: str | None = None,
):
    # The handler class is defined INSIDE this function, not at module
    # level: cloudpickle otherwise serialises a module-level class "by
    # reference" (module path + class name) assuming it'll be importable
    # server-side, which fails because Snowflake's sandbox never sees our
    # local `src` package. Nesting it here makes it unimportable by
    # reference, so cloudpickle falls back to serialising it by value
    # (full bytecode) instead - the standard workaround for this.
    class XLReinstatementUDTF:
        """Snowpark UDTF, partitioned by year, ordered by event_seq:
        Snowflake creates one instance of this class per partition and
        calls process() once per row in order, so `self.remaining_pool` is
        genuine running state carried across the partition - the guide's
        step 9 ask ('Snowpark UDTF partitioned by year, with process() per
        row and state across the partition'), as opposed to the
        closed-form vectorised cumulative-sum approach used in the
        Python/SQL references."""

        def __init__(self):
            self.remaining_pool = None

        def process(self, event_id: int, event_seq: int, loss_amount: float,
                    retention: float, limit: float, total_year_cap: float):
            if self.remaining_pool is None:
                self.remaining_pool = total_year_cap

            per_occ_capped = min(max(loss_amount - retention, 0.0), limit)
            recovery = min(per_occ_capped, self.remaining_pool)
            self.remaining_pool -= recovery
            yield (event_id, event_seq, recovery)

    kwargs = {}
    if is_permanent:
        kwargs["stage_location"] = stage_location

    return udtf(
        XLReinstatementUDTF,
        output_schema=_OUTPUT_SCHEMA,
        input_types=[IntegerType(), IntegerType(), FloatType(), FloatType(), FloatType(), FloatType()],
        name=name,
        is_permanent=is_permanent,
        replace=True,
        **kwargs,
    )


def upload_plt(session: Session, plt: pd.DataFrame):
    """Uploads the PLT once; reuse the returned Snowpark DataFrame across
    every treaty applied to the SAME PLT (see
    apply_registered_xl_udtf_on_upload) instead of re-uploading per treaty -
    uploading is a fixed cost per PLT, not per treaty call."""
    # session.create_dataframe(pandas_df) creates quoted, case-preserving
    # column identifiers; uppercasing first avoids a quoting mismatch when
    # referencing them as plain (unquoted, case-folded) column names below.
    upload_df = plt[["year_id", "event_id", "event_seq", "loss_amount"]].copy()
    upload_df.columns = [c.upper() for c in upload_df.columns]
    return session.create_dataframe(upload_df)


def apply_registered_xl_udtf_on_upload(
    xl_udtf,
    input_df,
    retention: float,
    limit: float,
    num_reinstatements: int,
    reinstatement_rate: float,
    premium: float,
) -> pd.DataFrame:
    """Same computation as apply_registered_xl_udtf, but against an
    already-uploaded PLT (see upload_plt) - the efficient path when
    applying many treaties to the same PLT, since neither UDTF registration
    nor the PLT upload need repeating per treaty."""
    retention, limit = float(retention), float(limit)
    total_year_cap = limit * (1 + int(num_reinstatements))
    reinstatement_rate, premium = float(reinstatement_rate), float(premium)

    result_df = input_df.select(
        input_df["YEAR_ID"],
        xl_udtf(
            input_df["EVENT_ID"], input_df["EVENT_SEQ"], input_df["LOSS_AMOUNT"],
            lit(retention), lit(limit), lit(total_year_cap),
        ).over(partition_by=[input_df["YEAR_ID"]], order_by=[input_df["EVENT_SEQ"]]),
    )

    result = result_df.to_pandas()
    result.columns = [c.lower() for c in result.columns]
    result = result.sort_values(["year_id", "event_seq"]).reset_index(drop=True)

    # reinstated_amount / reinstatement_premium derived client-side from the
    # per-row recovery the UDTF already computed, same formula as elsewhere
    cum_after = result.groupby("year_id")["recovery"].cumsum()
    cum_before = cum_after - result["recovery"]
    reinstated_amount = (
        np.minimum(cum_after, total_year_cap) - np.maximum(cum_before, limit)
    ).clip(lower=0)

    result["reinstated_amount"] = reinstated_amount
    result["reinstatement_premium"] = premium * reinstated_amount / limit * reinstatement_rate
    return result


def apply_registered_xl_udtf(
    xl_udtf,
    session: Session,
    plt: pd.DataFrame,
    retention: float,
    limit: float,
    num_reinstatements: int,
    reinstatement_rate: float,
    premium: float,
) -> pd.DataFrame:
    """Convenience wrapper: uploads `plt` fresh, then applies the UDTF once.
    Fine for a single call; applying MANY treaties to the same PLT should
    instead call upload_plt() once and reuse it via
    apply_registered_xl_udtf_on_upload() - see run_snowpark_xl_with_reinstatements
    vs that pattern, and the Step 12 benchmark notes in docs/decisions.md."""
    input_df = upload_plt(session, plt)
    return apply_registered_xl_udtf_on_upload(
        xl_udtf, input_df, retention, limit, num_reinstatements, reinstatement_rate, premium
    )


def run_snowpark_xl_with_reinstatements(
    session: Session,
    plt: pd.DataFrame,
    retention: float,
    limit: float,
    num_reinstatements: int,
    reinstatement_rate: float,
    premium: float,
) -> pd.DataFrame:
    """Registers the UDTF fresh and applies it once - convenient for a
    single standalone call (tests, ad hoc use); see apply_registered_xl_udtf
    to reuse one registration across many calls."""
    xl_udtf = register_xl_reinstatement_udtf(session)
    return apply_registered_xl_udtf(
        xl_udtf, session, plt, retention, limit, num_reinstatements, reinstatement_rate, premium
    )
