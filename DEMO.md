# Demo script (Phase II)

Numbers below are from `results/experiments.md` (MySQL 8.4.13, 1 GB buffer
pool, median of 3 EXPLAIN ANALYZE runs). Live runs in the Index Lab will differ
by a few percent.

Before class: `cd ~/Downloads/flight-weather-db && ./start.sh`, then click
through each page once so the tables are in memory. The database is already
loaded; the demo does not rerun the pipeline. Leave the indexes at the
recommended design (Setup, "Apply recommended indexes"); step D changes them
live and step F puts them back.

## Run of show (12 minutes, 3 left for questions)

| time | section | page | guideline item |
|---|---|---|---|
| 0:00-1:30 | A. Data acquisition | Data and database | data acquisition, preprocessing |
| 1:30-3:00 | B. Database | Data and database | schema, loaded data |
| 3:00-5:30 | C. Query workload: Q2, Q4, one chart | Query workload | workload |
| 5:30-9:00 | D. F1 live: no index, composite, column order | Index Lab | physical design |
| 9:00-11:00 | E. One query-processing result, plus theory vs MySQL | Recorded results | query processing |
| 11:00-12:00 | F. Final design, restore | Setup / Index Lab | final physical design |

If time runs short, cut the F1-sweep in D and keep E to one table.

## A. Data acquisition (Data and database page, Pipeline)

* Three sources: BTS monthly on-time zips (Jan to Jun 2026), Open-Meteo hourly
  archive (one request per airport, 356 airports), OpenFlights for coordinates
  and time zones, with OurAirports as the fallback.
* The transformation worth explaining: BTS times are local. Each is converted to
  UTC with the airport's tz zone, because the range crosses the March DST change
  and Open-Meteo returns UTC. Join key: (airport, UTC hour).
* Point at the rows-per-month table: rows read, kept, and each drop reason.
* Full pipeline: 16 minutes end to end on this laptop, so it is not run live.
  Show the Setup page buttons and say each step is cached and resumable.

## B. Database (same page)

* 3,488,372 flights; 1,572,096 hourly weather rows (356 airports x 4,416 hours,
  every hour from Dec 31 to Jul 2); 752,722 delay-cause rows (21.6% of flights
  arrived 15+ minutes late); about 660 MB of data plus indexes.
* Six tables. Show the ER diagram, then `CREATE TABLE flight`.
* "One flight at a time": a delayed flight joined to its carrier, both airports,
  its delay causes, and the origin weather in its departure hour.
* Integrity checks: all 0, including "flights with no origin weather".

## C. Query workload (Query workload page)

State the question, then run:

* **Q2**: late departures from one airport between two dates.
* **Q4**: weather at the origin for weather-coded delays vs other delays vs
  flights that were not delayed. The project's main question: do
  carrier-reported weather delays line up with measured weather?
  Result (Jan 1 to Jun 30, cancelled and diverted flights excluded):

  | group | flights | precip mm/h | gust km/h | hours with precip code |
  |---|---|---|---|---|
  | weather delay reported | 45,928 | 0.56 | 31.0 | 43.5% |
  | delayed, other cause | 706,794 | 0.17 | 28.8 | 20.0% |
  | not delayed 15+ min | 2,649,899 | 0.09 | 25.7 | 13.2% |

  Say: weather-coded delays left in hours with 6x the precipitation of on-time
  flights and 3x that of other delays, and 43.5% of them in a precipitation
  hour vs 13.2%. So the coding lines up with measured weather. But 56.5% of
  weather-coded delays left in an hour with no precipitation at the origin:
  the cause can be at the destination or en route, and the query counts any
  weather minutes, even when weather was a small part of the delay.
  BTS also counts non-extreme weather under NAS, not under weather [6], which
  may be part of why "other cause" delays (20.0%) sit above on-time flights
  (13.2%).
* **Q3** (chart: on-time % by carrier and month) or **Q5** (chart: delay risk
  by local departure hour).

## D. Physical-design experiment (Index Lab, F1, Q2)

1. F1, design "no index", Apply. The FK index on origin_id disappears from the
   index table: InnoDB builds an index for every FK column, so the FK had to go
   to get a true baseline.
2. ORD, 1 day, Run: `ALL`, full scan, about 810 ms, estimated 3,469,400 rows.
3. Design (origin_id, flight_date), Apply, Run: `ref` on `x_origin_date`,
   about 0.7 ms, estimated 883 rows. About 1,100 times faster.
4. Column order, ORD all months:
   * (origin_id, flight_date): `range`, 179 ms.
   * (flight_date, origin_id): not used, table scan, 827 ms.
   With origin_id first, the equality on origin_id plus the date range read
   one contiguous slice of the B+ tree (ORD's entries only). With the date
   first, a six-month date range covers the whole index; origin_id can only
   filter entries inside that range, not narrow it, so the optimizer scans the
   table instead.
   For 1 day both orders run in under 1 ms, because a single date makes both
   columns equality conditions.
5. Selectivity: with (origin_id) alone, the small airport PAE (753 departures)
   takes 0.6 ms, but ORD takes 135 ms, because `ref` reads all 180,355 ORD rows
   and then filters by date.

Optional, Recorded results, F1-sweep (only INDEX(flight_date)):

| date range (share of rows) | optimizer picks | forced index | table scan |
|---|---|---|---|
| 14 days (7.1%) | index, 219 ms | 213 ms | 833 ms |
| 30 days (15.2%) | **scan**, 816 ms | **449 ms** | 811 ms |
| 45 days (22.8%) | **scan**, 823 ms | **686 ms** | 815 ms |
| 60 days (30.9%) | scan, 827 ms | 925 ms | 812 ms |

The optimizer switches to a table scan between 7% and 15% of rows, but the
index stays faster until somewhere between 23% and 31%. So the optimizer
switches too early here. A likely reason, worth saying as a hypothesis: the
whole table is in the 1 GB buffer pool, so each lookup through the index costs
a memory read, while the cost model prices those lookups closer to disk reads.
MySQL's cost constants (`io_block_read_cost`, `memory_block_read_cost`) are in
the `mysql.engine_cost` table.

## E. Query processing (pick one)

**Sorting (F2, Q8: 10 most delayed arrivals in a week)**

| design | LIMIT 10 with joins | LIMIT 10, flight only | no LIMIT |
|---|---|---|---|
| no index | 831 ms, 4 merge passes, no heap | 713 ms, 0 passes, heap | 970 ms |
| (arr_delay) | **0.18 ms**, backward index scan | 0.17 ms | 961 ms (index not used) |
| (flight_date) | 129 ms, 4 passes, no heap | 99 ms, 0 passes, heap | 264 ms |

* With `LIMIT 10` and the joins to `airport`, MySQL still sorts all 129,046
  rows of the week (merge passes, `priority_queue = False`). It cannot push the
  limit below an inner join, because the join could drop rows. Drop the joins and
  it keeps a 10-row heap instead (`priority_queue = True`, 0 merge passes).
* INDEX(arr_delay): the index is already in delay order, so MySQL reads it
  backward and stops after 10 rows that fall in the week. 0.18 ms vs 831 ms.
* Without LIMIT the optimizer ignores INDEX(arr_delay): it would have to read the
  whole index plus 3.47 million row lookups.
* External sort (F2-sort): merge passes go 25, 4, 1, 0 as sort_buffer_size goes
  32 KB, 256 KB, 1 MB, 8 MB, but time stays at 956 to 1,005 ms. The 3.47M-row
  scan (about 800 ms) dominates, and 129,046 rows is a small sort. The merge
  passes are real but cheap here.

**Joins (F3, Q4)**

| | 7 days | all months | all months, 32 MB join buffer |
|---|---|---|---|
| index nested loop (`eq_ref` on weather PK) | **1,363 ms** | 8,106 ms | |
| hash join (unindexed weather copy) | 2,044 ms | 7,376 ms | **6,462 ms** |

* For 7 days the index nested-loop join wins: few flights probe, and a hash join
  must build a hash table on all 1.57 million weather rows first.
* For all months the hash join wins: 3.4 million probes cost more as B+ tree
  lookups than one build pass (the build took 323 ms) plus hash probes.
  A larger join buffer helps more (6,462 vs 7,376 ms), because the hash table
  needs fewer chunks spilled to disk.
* In the plan, the left join to `flight_delay_cause` (3.4 million primary-key
  lookups) takes about 2.4 of the 7.4 seconds: the largest single cost in Q4.

**Index-provided order and covering index (F4, Q6: one aircraft's day)**

| design | access | Extra | time |
|---|---|---|---|
| no index | ALL | Using filesort | 1,040 ms |
| (tail_number) | ref, 1,377 rows | Using filesort | 5.09 ms |
| (tail_number, sched_dep_utc) | range, 14 rows | no filesort | 0.12 ms |
| covering | range, 14 rows | Using index | 0.03 ms |

* (tail_number) reads all 1,377 of that aircraft's flights over six months,
  then sorts. Adding sched_dep_utc reads only that day's 14 legs, already in
  order, so the filesort disappears.
* The covering index removes the 14 clustered-index lookups ("Using index"),
  0.12 to 0.03 ms. 4x, but both are under a millisecond, and the index
  carries 8 columns.

## E2. Textbook algorithms vs what MySQL 8.4 did

Say this after the E table. One or two rows are enough live; the rest is for
questions.

**Joins.** Textbook options: (block) nested loop, index nested loop,
sort-merge, hash (in-memory or grace/partitioned). MySQL 8.4 has nested loop,
index nested loop (`eq_ref`/`ref` in EXPLAIN), Batched Key Access (off by
default), and hash join. It has no sort-merge join, and since 8.0.20 hash join
replaced block nested loop for joins with no usable index [1][2][3].

| textbook (I/O cost, B = pages, T = rows) | what F3 showed |
|---|---|
| index NL: B(R) + T(R) x (cost of one index probe) | `eq_ref` on the weather PK. Wins at 7 days (1,363 vs 2,044 ms): few probes. |
| hash join: B(R) + B(S) in memory; 3(B(R) + B(S)) if partitioned to disk | Wins at all months (7,376 vs 8,106 ms). Build 323 ms once, then cheap probes. More join buffer means fewer spilled chunks: 6,462 ms. |
| sort-merge: sort both, then one merge pass | Not available in MySQL. Would need both inputs sorted on (airport, hour). |
| block NL: B(R) + B(R) x B(S) / M | Replaced by hash join in 8.0.20, so not reachable. |

The crossover matches the formulas: index NL cost grows with the number of
outer rows (T(R)), hash join cost is almost flat once the build side is paid.

**Sorting.** Textbook: in-memory sort when the input fits, external merge sort
(sorted runs, then merge passes) when it does not, and a top-N heap when only
N rows are needed. MySQL's filesort does all three [4]:

* In memory: F2-sort at 8 MB, 0 merge passes.
* External merge: 25, 4, 1 merge passes at 32 KB, 256 KB, 1 MB
  (`Sort_merge_passes`). Number of passes falls roughly with log of
  (runs / buffer), as the textbook says.
* Top-N heap: `priority_queue = True` for Q8 without joins. With the joins,
  MySQL does not use it.
* No sort at all: an index already in the right order (F2 `arr_delay`,
  F4 `(tail_number, sched_dep_utc)`). The textbook "avoid the sort with a
  clustered or ordered index" case.

**Grouping.** Textbook: hash aggregation or sort-based aggregation. MySQL uses an
internal temporary table (hash-like, `Using temporary`) or reads groups in
index order (loose or tight index scan) [5]. Q5 with the recommended index
shows `Using temporary; Using filesort`: the temp table groups by local hour,
then a sort orders the 24 result rows.

**Selection.** Textbook: scan vs index, chosen by selectivity. F1-sweep is
the case where the optimizer's estimate and the measured crossover disagree
(switches at 7-15% of rows, index still faster up to 23-31%).

Sources:
1. [MySQL 8.4: Nested-Loop Join Algorithms](https://dev.mysql.com/doc/refman/8.4/en/nested-loop-joins.html)
2. [MySQL 8.4: Hash Join Optimization](https://dev.mysql.com/doc/refman/8.4/en/hash-joins.html)
3. [MySQL 8.4: Block Nested-Loop and Batched Key Access Joins](https://dev.mysql.com/doc/refman/8.4/en/bnl-bka-optimization.html)
4. [MySQL 8.4: ORDER BY Optimization](https://dev.mysql.com/doc/refman/8.4/en/order-by-optimization.html)
5. [MySQL 8.4: GROUP BY Optimization](https://dev.mysql.com/doc/refman/8.4/en/group-by-optimization.html)
6. [BTS: Understanding the Reporting of Causes of Flight Delays and Cancellations](https://www.bts.gov/topics/airlines-and-airports/understanding-reporting-causes-flight-delays-and-cancellations)

## F. Final physical design (Setup page, section 3)

Recommended: the baseline plus three indexes.

| index | serves | measured gain |
|---|---|---|
| (origin_id, flight_date) | Q2, Q5; also the origin FK | Q2 ORD 1 day: 810 ms to 0.7 ms |
| (tail_number, sched_dep_utc) | Q6 | 1,040 ms to 0.12 ms, no filesort |
| (arr_delay) | Q8 with LIMIT | 831 ms to 0.18 ms |

* InnoDB drops the index it created for the origin FK once
  (origin_id, flight_date) exists, because the new index can enforce the FK.
  So the net change is +2 indexes on `flight`.
* Not added: (flight_date) alone (Q2 and Q8 are better served by the indexes
  above; the optimizer stops using it past ~7% of rows) and the covering index
  for Q6 (0.12 to 0.03 ms: 4x, but under 1 ms either way, for an 8-column
  index).
* Cost: each index slows inserts and `LOAD DATA` and takes space. Not measured
  here; the workload is read-only after the monthly load.
* After the live F1 in step D, click "Apply recommended indexes" so the app
  ends on this design. `python experiments.py final` does the same.

## Likely questions

* Why UTC? Weather joins and cross-airport comparisons stay correct across time
  zones and the DST change.
* Why a surrogate key? InnoDB stores the primary key in every secondary index
  entry; a 4-byte key keeps every index smaller than a 4-column natural key.
* Why drop the FK in F1? The FK forces an index on origin_id, so without dropping
  it there is no true no-index baseline.
* Why EXPLAIN ANALYZE times? They measure execution inside the server and leave
  out transferring large results to Python.
* Why did the optimizer pick a slower plan at 30 days? See the F1-sweep note:
  the cost model's lookup cost vs an in-memory table.
