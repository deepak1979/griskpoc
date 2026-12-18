"""
Derives oasis_e2e_elt.csv for this project's own pipeline (LANDING.ELT_RAW
shape: event_id, annual_rate, mean_loss, std_indep, std_corr, max_exposure,
peril, region) from the Oasis E2E job's own real GUL output for the
synthetic exposure book - same technique oasis-poc/piwind_demo_data/ used
for PiWind's own bundled fixture, just pointed at PRODUCTION.
OASIS_E2E_EVENT_LOSSES instead of the original demo's melt files directly.

annual_rate = 1/1000 for every event: PiWind's real occurrence_lt.csv is a
single 1,000-year long-term event set where each event occurs exactly once
(see oasis-poc/piwind_model/model_data/PiWind/occurrence_lt.csv) - same
ASSUMPTION already recorded in docs/decisions.md for piwind_elt.csv.

std_indep floored at 15% of mean_loss - same ASSUMPTION as piwind_elt.csv:
the real per-event SD collapses to ~0 at this granularity, and this
project's gamma-fit simulate step needs std > 0.
"""
import snowflake.connector

RUN_ID = "e2e-seed-run-01"
OUT_PATH = "C:/Users/deepa/projects/chubb-grisk-poc/oasis-poc/piwind_e2e_demo_data/piwind_e2e_elt.csv"


def main():
    conn = snowflake.connector.connect(connection_name="chubb_grisk")
    cur = conn.cursor()
    cur.execute(
        "SELECT EVENT_ID, GUL_MEAN_LOSS FROM GRISK_POC.PRODUCTION.OASIS_E2E_EVENT_LOSSES "
        "WHERE RUN_ID = %s AND GUL_MEAN_LOSS > 0 ORDER BY EVENT_ID",
        (RUN_ID,),
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()

    if not rows:
        raise RuntimeError(f"No non-zero-loss events found for run_id={RUN_ID} - has the seed job finished?")

    with open(OUT_PATH, "w", newline="") as f:
        f.write("event_id,annual_rate,mean_loss,std_indep,std_corr,max_exposure,peril,region\n")
        for event_id, mean_loss in rows:
            mean_loss = float(mean_loss)
            std = max(mean_loss * 0.15, 1.0)
            f.write(f"{event_id},0.001,{mean_loss:.2f},{std:.2f},0.0,{mean_loss:.2f},WW1,UK\n")

    print(f"Wrote {len(rows)} events to {OUT_PATH}")
    print(f"mean_loss range: {min(r[1] for r in rows):,.0f} .. {max(r[1] for r in rows):,.0f}")
    print(f"sum of mean_loss (GUL total, non-zero events): {sum(r[1] for r in rows):,.0f}")


if __name__ == "__main__":
    main()
