# Physical-design experiments

MySQL 8.4.13, InnoDB buffer pool 1024 MB. Times are the median of EXPLAIN ANALYZE runs after one warm-up (server time to the root operator's last row).

| table               |    rows |   data_mb |   index_mb |
|:--------------------|--------:|----------:|-----------:|
| airport             |     356 |       0.1 |        0   |
| cancellation_reason |       4 |       0   |        0   |
| carrier             |      13 |       0   |        0   |
| flight              | 3488372 |     271.8 |      290.5 |
| flight_delay_cause  |  752722 |      25.5 |        0   |
| weather_hourly      | 1572096 |      74.6 |        0   |


## F1

| design                   | condition                            | flight_access         |   est_rows | extra                                              |   median_ms |   sort_merge_passes_per_run |
|:-------------------------|:-------------------------------------|:----------------------|-----------:|:---------------------------------------------------|------------:|----------------------------:|
| no index                 | ORD (180,355 departures), 1 day      | ALL / -               |    3472866 | Using where; Using filesort                        |      808    |                           0 |
| no index                 | ORD (180,355 departures), all months | ALL / -               |    3472866 | Using where; Using filesort                        |      888    |                           1 |
| no index                 | PAE (753 departures), 1 day          | ALL / -               |    3472866 | Using where; Using filesort                        |      805    |                           0 |
| no index                 | PAE (753 departures), all months     | ALL / -               |    3472866 | Using where; Using filesort                        |      790    |                           0 |
| (origin_id)              | ORD (180,355 departures), 1 day      | ref / x_origin        |     355632 | Using where; Using filesort                        |      136    |                           0 |
| (origin_id)              | ORD (180,355 departures), all months | ref / x_origin        |     355632 | Using where; Using filesort                        |      164    |                           1 |
| (origin_id)              | PAE (753 departures), 1 day          | ref / x_origin        |        753 | Using where; Using filesort                        |        0.56 |                           0 |
| (origin_id)              | PAE (753 departures), all months     | ref / x_origin        |        753 | Using where; Using filesort                        |        0.69 |                           0 |
| (flight_date)            | ORD (180,355 departures), 1 day      | ref / x_date          |      32368 | Using where; Using filesort                        |       12.9  |                           0 |
| (flight_date)            | ORD (180,355 departures), all months | ALL / -               |    3472000 | Using where; Using filesort                        |      838    |                           1 |
| (flight_date)            | PAE (753 departures), 1 day          | ref / x_date          |      32368 | Using where; Using filesort                        |       12.6  |                           0 |
| (flight_date)            | PAE (753 departures), all months     | ALL / -               |    3472000 | Using where; Using filesort                        |      787    |                           0 |
| (origin_id, flight_date) | ORD (180,355 departures), 1 day      | ref / x_origin_date   |        883 | Using where; Using filesort                        |        0.75 |                           0 |
| (origin_id, flight_date) | ORD (180,355 departures), all months | range / x_origin_date |     368440 | Using index condition; Using where; Using filesort |      177    |                           1 |
| (origin_id, flight_date) | PAE (753 departures), 1 day          | ref / x_origin_date   |          4 | Using where; Using filesort                        |        0.01 |                           0 |
| (origin_id, flight_date) | PAE (753 departures), all months     | range / x_origin_date |        753 | Using index condition; Using where; Using filesort |        0.71 |                           0 |
| (flight_date, origin_id) | ORD (180,355 departures), 1 day      | ref / x_date_origin   |        883 | Using where; Using filesort                        |        0.79 |                           0 |
| (flight_date, origin_id) | ORD (180,355 departures), all months | ALL / -               |    3473733 | Using where; Using filesort                        |      825    |                           1 |
| (flight_date, origin_id) | PAE (753 departures), 1 day          | ref / x_date_origin   |          4 | Using where; Using filesort                        |        0.01 |                           0 |
| (flight_date, origin_id) | PAE (753 departures), all months     | ALL / -               |    3473733 | Using where; Using filesort                        |      828    |                           0 |

<details><summary>EXPLAIN ANALYZE plans</summary>


**no index | ORD (180,355 departures), 1 day**

```
-> Limit: 100 row(s)  (cost=701815 rows=100) (actual time=801..801 rows=100 loops=1)
    -> Nested loop inner join  (cost=701815 rows=3.47e+6) (actual time=801..801 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=351635 rows=3.47e+6) (actual time=801..801 rows=100 loops=1)
            -> Filter: ((f.flight_date = DATE'2026-01-01') and (f.origin_id = 13930) and (f.dep_delay >= 15))  (cost=351635 rows=3.47e+6) (actual time=0.728..801 rows=291 loops=1)
                -> Table scan on f  (cost=351635 rows=3.47e+6) (actual time=0.171..714 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=582e-6..597e-6 rows=1 loops=100)
```

**no index | ORD (180,355 departures), all months**

```
-> Limit: 100 row(s)  (cost=702136 rows=100) (actual time=969..969 rows=100 loops=1)
    -> Nested loop inner join  (cost=702136 rows=3.47e+6) (actual time=969..969 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=351635 rows=3.47e+6) (actual time=969..969 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.flight_date between '2026-01-01' and '2026-06-30') and (f.dep_delay >= 15))  (cost=351635 rows=3.47e+6) (actual time=0.215..958 rows=46394 loops=1)
                -> Table scan on f  (cost=351635 rows=3.47e+6) (actual time=0.171..847 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=681e-6..695e-6 rows=1 loops=100)
```

**no index | PAE (753 departures), 1 day**

```
-> Limit: 100 row(s)  (cost=701815 rows=100) (actual time=837..837 rows=2 loops=1)
    -> Nested loop inner join  (cost=701815 rows=3.47e+6) (actual time=837..837 rows=2 loops=1)
        -> Sort: f.dep_delay DESC  (cost=351635 rows=3.47e+6) (actual time=837..837 rows=2 loops=1)
            -> Filter: ((f.flight_date = DATE'2026-01-01') and (f.origin_id = 14004) and (f.dep_delay >= 15))  (cost=351635 rows=3.47e+6) (actual time=18.3..837 rows=2 loops=1)
                -> Table scan on f  (cost=351635 rows=3.47e+6) (actual time=0.181..749 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=0.00421..0.00423 rows=1 loops=2)
```

**no index | PAE (753 departures), all months**

```
-> Limit: 100 row(s)  (cost=702136 rows=100) (actual time=814..814 rows=80 loops=1)
    -> Nested loop inner join  (cost=702136 rows=3.47e+6) (actual time=814..814 rows=80 loops=1)
        -> Sort: f.dep_delay DESC  (cost=351635 rows=3.47e+6) (actual time=814..814 rows=80 loops=1)
            -> Filter: ((f.origin_id = 14004) and (f.flight_date between '2026-01-01' and '2026-06-30') and (f.dep_delay >= 15))  (cost=351635 rows=3.47e+6) (actual time=18.2..814 rows=80 loops=1)
                -> Table scan on f  (cost=351635 rows=3.47e+6) (actual time=0.191..736 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=428e-6..444e-6 rows=1 loops=80)
```

**(origin_id) | ORD (180,355 departures), 1 day**

```
-> Limit: 100 row(s)  (cost=52757 rows=100) (actual time=136..136 rows=100 loops=1)
    -> Nested loop inner join  (cost=52757 rows=355632) (actual time=136..136 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=14230 rows=355632) (actual time=136..136 rows=100 loops=1)
            -> Filter: ((f.flight_date = DATE'2026-01-01') and (f.dep_delay >= 15))  (cost=14230 rows=355632) (actual time=0.818..136 rows=291 loops=1)
                -> Index lookup on f using x_origin (origin_id=13930)  (cost=14230 rows=355632) (actual time=0.807..131 rows=180355 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=555e-6..572e-6 rows=1 loops=100)
```

**(origin_id) | ORD (180,355 departures), all months**

```
-> Limit: 100 row(s)  (cost=53217 rows=100) (actual time=162..162 rows=100 loops=1)
    -> Nested loop inner join  (cost=53217 rows=355632) (actual time=162..162 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=14362 rows=355632) (actual time=162..162 rows=100 loops=1)
            -> Filter: ((f.flight_date between '2026-01-01' and '2026-06-30') and (f.dep_delay >= 15))  (cost=14362 rows=355632) (actual time=0.744..152 rows=46394 loops=1)
                -> Index lookup on f using x_origin (origin_id=13930)  (cost=14362 rows=355632) (actual time=0.74..128 rows=180355 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=569e-6..586e-6 rows=1 loops=100)
```

**(origin_id) | PAE (753 departures), 1 day**

```
-> Limit: 100 row(s)  (cost=272 rows=100) (actual time=0.561..0.562 rows=2 loops=1)
    -> Nested loop inner join  (cost=272 rows=753) (actual time=0.561..0.562 rows=2 loops=1)
        -> Sort: f.dep_delay DESC  (cost=191 rows=753) (actual time=0.56..0.56 rows=2 loops=1)
            -> Filter: ((f.flight_date = DATE'2026-01-01') and (f.dep_delay >= 15))  (cost=191 rows=753) (actual time=0.0513..0.559 rows=2 loops=1)
                -> Index lookup on f using x_origin (origin_id=14004)  (cost=191 rows=753) (actual time=0.0508..0.54 rows=753 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.254 rows=1) (actual time=438e-6..478e-6 rows=1 loops=2)
```

**(origin_id) | PAE (753 departures), all months**

```
-> Limit: 100 row(s)  (cost=273 rows=100) (actual time=0.656..0.692 rows=80 loops=1)
    -> Nested loop inner join  (cost=273 rows=753) (actual time=0.655..0.69 rows=80 loops=1)
        -> Sort: f.dep_delay DESC  (cost=191 rows=753) (actual time=0.654..0.657 rows=80 loops=1)
            -> Filter: ((f.flight_date between '2026-01-01' and '2026-06-30') and (f.dep_delay >= 15))  (cost=191 rows=753) (actual time=0.0528..0.646 rows=80 loops=1)
                -> Index lookup on f using x_origin (origin_id=14004)  (cost=191 rows=753) (actual time=0.0521..0.55 rows=753 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.254 rows=1) (actual time=334e-6..350e-6 rows=1 loops=80)
```

**(flight_date) | ORD (180,355 departures), 1 day**

```
-> Limit: 100 row(s)  (cost=11706 rows=100) (actual time=12.8..12.9 rows=100 loops=1)
    -> Nested loop inner join  (cost=11706 rows=32368) (actual time=12.8..12.9 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=8200 rows=32368) (actual time=12.8..12.8 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.dep_delay >= 15))  (cost=8200 rows=32368) (actual time=0.864..12.8 rows=291 loops=1)
                -> Index lookup on f using x_date (flight_date=DATE'2026-01-01')  (cost=8200 rows=32368) (actual time=0.855..12.4 rows=17388 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=507e-6..523e-6 rows=1 loops=100)
```

**(flight_date) | ORD (180,355 departures), all months**

```
-> Limit: 100 row(s)  (cost=713213 rows=100) (actual time=823..823 rows=100 loops=1)
    -> Nested loop inner join  (cost=713213 rows=3.47e+6) (actual time=823..823 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=351548 rows=3.47e+6) (actual time=823..823 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.flight_date between '2026-01-01' and '2026-06-30') and (f.dep_delay >= 15))  (cost=351548 rows=3.47e+6) (actual time=0.209..813 rows=46394 loops=1)
                -> Table scan on f  (cost=351548 rows=3.47e+6) (actual time=0.165..711 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=590e-6..604e-6 rows=1 loops=100)
```

**(flight_date) | PAE (753 departures), 1 day**

```
-> Limit: 100 row(s)  (cost=11706 rows=100) (actual time=12.6..12.6 rows=2 loops=1)
    -> Nested loop inner join  (cost=11706 rows=32368) (actual time=12.6..12.6 rows=2 loops=1)
        -> Sort: f.dep_delay DESC  (cost=8200 rows=32368) (actual time=12.6..12.6 rows=2 loops=1)
            -> Filter: ((f.origin_id = 14004) and (f.dep_delay >= 15))  (cost=8200 rows=32368) (actual time=2.64..12.6 rows=2 loops=1)
                -> Index lookup on f using x_date (flight_date=DATE'2026-01-01')  (cost=8200 rows=32368) (actual time=0.809..12.2 rows=17388 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=729e-6..771e-6 rows=1 loops=2)
```

**(flight_date) | PAE (753 departures), all months**

```
-> Limit: 100 row(s)  (cost=713213 rows=100) (actual time=784..784 rows=80 loops=1)
    -> Nested loop inner join  (cost=713213 rows=3.47e+6) (actual time=784..784 rows=80 loops=1)
        -> Sort: f.dep_delay DESC  (cost=351548 rows=3.47e+6) (actual time=784..784 rows=80 loops=1)
            -> Filter: ((f.origin_id = 14004) and (f.flight_date between '2026-01-01' and '2026-06-30') and (f.dep_delay >= 15))  (cost=351548 rows=3.47e+6) (actual time=17.3..784 rows=80 loops=1)
                -> Table scan on f  (cost=351548 rows=3.47e+6) (actual time=0.176..708 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=434e-6..448e-6 rows=1 loops=80)
```

**(origin_id, flight_date) | ORD (180,355 departures), 1 day**

```
-> Limit: 100 row(s)  (cost=412 rows=100) (actual time=0.685..0.745 rows=100 loops=1)
    -> Nested loop inner join  (cost=412 rows=883) (actual time=0.685..0.742 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=250 rows=883) (actual time=0.684..0.686 rows=100 loops=1)
            -> Filter: (f.dep_delay >= 15)  (cost=250 rows=883) (actual time=0.0618..0.648 rows=291 loops=1)
                -> Index lookup on f using x_origin_date (origin_id=13930, flight_date=DATE'2026-01-01')  (cost=250 rows=883) (actual time=0.0612..0.624 rows=883 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=469e-6..483e-6 rows=1 loops=100)
```

**(origin_id, flight_date) | ORD (180,355 departures), all months**

```
-> Limit: 100 row(s)  (cost=233343 rows=100) (actual time=175..175 rows=100 loops=1)
    -> Nested loop inner join  (cost=233343 rows=368440) (actual time=175..175 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=165798 rows=368440) (actual time=175..175 rows=100 loops=1)
            -> Filter: (f.dep_delay >= 15)  (cost=165798 rows=368440) (actual time=1.21..166 rows=46394 loops=1)
                -> Index range scan on f using x_origin_date over (origin_id = 13930 AND '2026-01-01' <= flight_date <= '2026-06-30'), with index condition: ((f.origin_id = 13930) and (f.flight_date between '2026-01-01' and '2026-06-30'))  (cost=165798 rows=368440) (actual time=1.21..161 rows=180355 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=598e-6..615e-6 rows=1 loops=100)
```

**(origin_id, flight_date) | PAE (753 departures), 1 day**

```
-> Limit: 100 row(s)  (cost=1.87 rows=4) (actual time=0.00667..0.007 rows=2 loops=1)
    -> Nested loop inner join  (cost=1.87 rows=4) (actual time=0.00658..0.00683 rows=2 loops=1)
        -> Sort: f.dep_delay DESC  (cost=1.13 rows=4) (actual time=0.00567..0.00575 rows=2 loops=1)
            -> Filter: (f.dep_delay >= 15)  (cost=1.13 rows=4) (actual time=0.00458..0.00487 rows=2 loops=1)
                -> Index lookup on f using x_origin_date (origin_id=14004, flight_date=DATE'2026-01-01')  (cost=1.13 rows=4) (actual time=0.00425..0.00467 rows=4 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.325 rows=1) (actual time=479e-6..479e-6 rows=1 loops=2)
```

**(origin_id, flight_date) | PAE (753 departures), all months**

```
-> Limit: 100 row(s)  (cost=477 rows=100) (actual time=0.691..0.727 rows=80 loops=1)
    -> Nested loop inner join  (cost=477 rows=753) (actual time=0.691..0.724 rows=80 loops=1)
        -> Sort: f.dep_delay DESC  (cost=339 rows=753) (actual time=0.69..0.692 rows=80 loops=1)
            -> Filter: (f.dep_delay >= 15)  (cost=339 rows=753) (actual time=0.0665..0.682 rows=80 loops=1)
                -> Index range scan on f using x_origin_date over (origin_id = 14004 AND '2026-01-01' <= flight_date <= '2026-06-30'), with index condition: ((f.origin_id = 14004) and (f.flight_date between '2026-01-01' and '2026-06-30'))  (cost=339 rows=753) (actual time=0.0662..0.666 rows=753 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=310e-6..327e-6 rows=1 loops=80)
```

**(flight_date, origin_id) | ORD (180,355 departures), 1 day**

```
-> Limit: 100 row(s)  (cost=412 rows=100) (actual time=0.723..0.787 rows=100 loops=1)
    -> Nested loop inner join  (cost=412 rows=883) (actual time=0.723..0.784 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=250 rows=883) (actual time=0.722..0.724 rows=100 loops=1)
            -> Filter: (f.dep_delay >= 15)  (cost=250 rows=883) (actual time=0.065..0.686 rows=291 loops=1)
                -> Index lookup on f using x_date_origin (flight_date=DATE'2026-01-01', origin_id=13930)  (cost=250 rows=883) (actual time=0.0644..0.662 rows=883 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=500e-6..515e-6 rows=1 loops=100)
```

**(flight_date, origin_id) | ORD (180,355 departures), all months**

```
-> Limit: 100 row(s)  (cost=713567 rows=100) (actual time=825..825 rows=100 loops=1)
    -> Nested loop inner join  (cost=713567 rows=3.47e+6) (actual time=825..825 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=351722 rows=3.47e+6) (actual time=825..825 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.flight_date between '2026-01-01' and '2026-06-30') and (f.dep_delay >= 15))  (cost=351722 rows=3.47e+6) (actual time=0.221..815 rows=46394 loops=1)
                -> Table scan on f  (cost=351722 rows=3.47e+6) (actual time=0.174..712 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=614e-6..631e-6 rows=1 loops=100)
```

**(flight_date, origin_id) | PAE (753 departures), 1 day**

```
-> Limit: 100 row(s)  (cost=1.87 rows=4) (actual time=0.007..0.00733 rows=2 loops=1)
    -> Nested loop inner join  (cost=1.87 rows=4) (actual time=0.00692..0.00713 rows=2 loops=1)
        -> Sort: f.dep_delay DESC  (cost=1.13 rows=4) (actual time=0.00592..0.00592 rows=2 loops=1)
            -> Filter: (f.dep_delay >= 15)  (cost=1.13 rows=4) (actual time=0.00479..0.00513 rows=2 loops=1)
                -> Index lookup on f using x_date_origin (flight_date=DATE'2026-01-01', origin_id=14004)  (cost=1.13 rows=4) (actual time=0.00446..0.00492 rows=4 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.325 rows=1) (actual time=500e-6..500e-6 rows=1 loops=2)
```

**(flight_date, origin_id) | PAE (753 departures), all months**

```
-> Limit: 100 row(s)  (cost=713567 rows=100) (actual time=829..829 rows=80 loops=1)
    -> Nested loop inner join  (cost=713567 rows=3.47e+6) (actual time=829..829 rows=80 loops=1)
        -> Sort: f.dep_delay DESC  (cost=351722 rows=3.47e+6) (actual time=829..829 rows=80 loops=1)
            -> Filter: ((f.origin_id = 14004) and (f.flight_date between '2026-01-01' and '2026-06-30') and (f.dep_delay >= 15))  (cost=351722 rows=3.47e+6) (actual time=18.4..829 rows=80 loops=1)
                -> Table scan on f  (cost=351722 rows=3.47e+6) (actual time=0.195..753 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=459e-6..473e-6 rows=1 loops=80)
```

</details>


## F1-sweep

| design                            | condition                 | flight_access   |   est_rows | extra                                              |   median_ms |   sort_merge_passes_per_run |
|:----------------------------------|:--------------------------|:----------------|-----------:|:---------------------------------------------------|------------:|----------------------------:|
| optimizer's choice                | 1 days (0.5% of rows)     | ref / x_date    |      32368 | Using where; Using filesort                        |        13.1 |                           0 |
| FORCE INDEX (x_date)              | 1 days (0.5% of rows)     | ref / x_date    |      32368 | Using where; Using filesort                        |        12.9 |                           0 |
| IGNORE INDEX (x_date): table scan | 1 days (0.5% of rows)     | ALL / -         |    3472000 | Using where; Using filesort                        |       828   |                           0 |
| optimizer's choice                | 7 days (3.7% of rows)     | range / x_date  |     261562 | Using index condition; Using where; Using filesort |       120   |                           0 |
| FORCE INDEX (x_date)              | 7 days (3.7% of rows)     | range / x_date  |     261562 | Using index condition; Using where; Using filesort |       141   |                           0 |
| IGNORE INDEX (x_date): table scan | 7 days (3.7% of rows)     | ALL / -         |    3472000 | Using where; Using filesort                        |       865   |                           0 |
| optimizer's choice                | 14 days (7.1% of rows)    | range / x_date  |     533596 | Using index condition; Using where; Using filesort |       221   |                           0 |
| FORCE INDEX (x_date)              | 14 days (7.1% of rows)    | range / x_date  |     533596 | Using index condition; Using where; Using filesort |       213   |                           0 |
| IGNORE INDEX (x_date): table scan | 14 days (7.1% of rows)    | ALL / -         |    3472000 | Using where; Using filesort                        |       811   |                           0 |
| optimizer's choice                | 30 days (15.2% of rows)   | ALL / -         |    3472000 | Using where; Using filesort                        |       826   |                           1 |
| FORCE INDEX (x_date)              | 30 days (15.2% of rows)   | range / x_date  |    1110186 | Using index condition; Using where; Using filesort |       451   |                           1 |
| IGNORE INDEX (x_date): table scan | 30 days (15.2% of rows)   | ALL / -         |    3472000 | Using where; Using filesort                        |       838   |                           1 |
| optimizer's choice                | 45 days (22.8% of rows)   | ALL / -         |    3472000 | Using where; Using filesort                        |       830   |                           1 |
| FORCE INDEX (x_date)              | 45 days (22.8% of rows)   | range / x_date  |    1693872 | Using index condition; Using where; Using filesort |       687   |                           1 |
| IGNORE INDEX (x_date): table scan | 45 days (22.8% of rows)   | ALL / -         |    3472000 | Using where; Using filesort                        |       826   |                           1 |
| optimizer's choice                | 60 days (30.9% of rows)   | ALL / -         |    3472000 | Using where; Using filesort                        |       835   |                           1 |
| FORCE INDEX (x_date)              | 60 days (30.9% of rows)   | range / x_date  |    1736000 | Using index condition; Using where; Using filesort |       923   |                           1 |
| IGNORE INDEX (x_date): table scan | 60 days (30.9% of rows)   | ALL / -         |    3472000 | Using where; Using filesort                        |       821   |                           1 |
| optimizer's choice                | 90 days (47.9% of rows)   | ALL / -         |    3472000 | Using where; Using filesort                        |       832   |                           1 |
| FORCE INDEX (x_date)              | 90 days (47.9% of rows)   | range / x_date  |    1736000 | Using index condition; Using where; Using filesort |      1439   |                           1 |
| IGNORE INDEX (x_date): table scan | 90 days (47.9% of rows)   | ALL / -         |    3472000 | Using where; Using filesort                        |       825   |                           1 |
| optimizer's choice                | 181 days (100.0% of rows) | ALL / -         |    3472000 | Using where; Using filesort                        |       827   |                           1 |
| FORCE INDEX (x_date)              | 181 days (100.0% of rows) | range / x_date  |    1736000 | Using index condition; Using where; Using filesort |      3002   |                           1 |
| IGNORE INDEX (x_date): table scan | 181 days (100.0% of rows) | ALL / -         |    3472000 | Using where; Using filesort                        |       837   |                           1 |

<details><summary>EXPLAIN ANALYZE plans</summary>


**optimizer's choice | 1 days (0.5% of rows)**

```
-> Limit: 100 row(s)  (cost=11706 rows=100) (actual time=12.9..13 rows=100 loops=1)
    -> Nested loop inner join  (cost=11706 rows=32368) (actual time=12.9..13 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=8200 rows=32368) (actual time=12.9..12.9 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.dep_delay >= 15))  (cost=8200 rows=32368) (actual time=0.824..12.9 rows=291 loops=1)
                -> Index lookup on f using x_date (flight_date=DATE'2026-01-01')  (cost=8200 rows=32368) (actual time=0.815..12.4 rows=17388 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=512e-6..527e-6 rows=1 loops=100)
```

**FORCE INDEX (x_date) | 1 days (0.5% of rows)**

```
-> Limit: 100 row(s)  (cost=11706 rows=100) (actual time=12.8..12.9 rows=100 loops=1)
    -> Nested loop inner join  (cost=11706 rows=32368) (actual time=12.8..12.9 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=8200 rows=32368) (actual time=12.8..12.8 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.dep_delay >= 15))  (cost=8200 rows=32368) (actual time=0.808..12.8 rows=291 loops=1)
                -> Index lookup on f using x_date (flight_date=DATE'2026-01-01')  (cost=8200 rows=32368) (actual time=0.799..12.3 rows=17388 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=515e-6..527e-6 rows=1 loops=100)
```

**IGNORE INDEX (x_date): table scan | 1 days (0.5% of rows)**

```
-> Limit: 100 row(s)  (cost=698907 rows=100) (actual time=843..843 rows=100 loops=1)
    -> Nested loop inner join  (cost=698907 rows=3.47e+6) (actual time=843..843 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=351548 rows=3.47e+6) (actual time=843..843 rows=100 loops=1)
            -> Filter: ((f.flight_date = DATE'2026-01-01') and (f.origin_id = 13930) and (f.dep_delay >= 15))  (cost=351548 rows=3.47e+6) (actual time=0.822..843 rows=291 loops=1)
                -> Table scan on f  (cost=351548 rows=3.47e+6) (actual time=0.194..756 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=580e-6..594e-6 rows=1 loops=100)
```

**optimizer's choice | 7 days (3.7% of rows)**

```
-> Limit: 100 row(s)  (cost=146039 rows=100) (actual time=112..112 rows=100 loops=1)
    -> Nested loop inner join  (cost=146039 rows=261562) (actual time=112..112 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=117703 rows=261562) (actual time=112..112 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.dep_delay >= 15))  (cost=117703 rows=261562) (actual time=1.03..112 rows=1318 loops=1)
                -> Index range scan on f using x_date over ('2026-01-01' <= flight_date <= '2026-01-07'), with index condition: (f.flight_date between '2026-01-01' and '2026-01-07')  (cost=117703 rows=261562) (actual time=1.02..108 rows=129046 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=528e-6..545e-6 rows=1 loops=100)
```

**FORCE INDEX (x_date) | 7 days (3.7% of rows)**

```
-> Limit: 100 row(s)  (cost=146039 rows=100) (actual time=120..120 rows=100 loops=1)
    -> Nested loop inner join  (cost=146039 rows=261562) (actual time=120..120 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=117703 rows=261562) (actual time=120..120 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.dep_delay >= 15))  (cost=117703 rows=261562) (actual time=1.13..120 rows=1318 loops=1)
                -> Index range scan on f using x_date over ('2026-01-01' <= flight_date <= '2026-01-07'), with index condition: (f.flight_date between '2026-01-01' and '2026-01-07')  (cost=117703 rows=261562) (actual time=1.12..117 rows=129046 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=589e-6..606e-6 rows=1 loops=100)
```

**IGNORE INDEX (x_date): table scan | 7 days (3.7% of rows)**

```
-> Limit: 100 row(s)  (cost=701962 rows=100) (actual time=865..865 rows=100 loops=1)
    -> Nested loop inner join  (cost=701962 rows=3.47e+6) (actual time=865..865 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=351548 rows=3.47e+6) (actual time=865..865 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.flight_date between '2026-01-01' and '2026-01-07') and (f.dep_delay >= 15))  (cost=351548 rows=3.47e+6) (actual time=0.642..865 rows=1318 loops=1)
                -> Table scan on f  (cost=351548 rows=3.47e+6) (actual time=0.221..761 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=589e-6..605e-6 rows=1 loops=100)
```

**optimizer's choice | 14 days (7.1% of rows)**

```
-> Limit: 100 row(s)  (cost=297924 rows=100) (actual time=220..221 rows=100 loops=1)
    -> Nested loop inner join  (cost=297924 rows=533596) (actual time=220..221 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=240118 rows=533596) (actual time=220..220 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.dep_delay >= 15))  (cost=240118 rows=533596) (actual time=1.06..220 rows=2476 loops=1)
                -> Index range scan on f using x_date over ('2026-01-01' <= flight_date <= '2026-01-14'), with index condition: (f.flight_date between '2026-01-01' and '2026-01-14')  (cost=240118 rows=533596) (actual time=1.05..214 rows=249343 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=585e-6..601e-6 rows=1 loops=100)
```

**FORCE INDEX (x_date) | 14 days (7.1% of rows)**

```
-> Limit: 100 row(s)  (cost=297924 rows=100) (actual time=212..212 rows=100 loops=1)
    -> Nested loop inner join  (cost=297924 rows=533596) (actual time=212..212 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=240118 rows=533596) (actual time=212..212 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.dep_delay >= 15))  (cost=240118 rows=533596) (actual time=0.994..211 rows=2476 loops=1)
                -> Index range scan on f using x_date over ('2026-01-01' <= flight_date <= '2026-01-14'), with index condition: (f.flight_date between '2026-01-01' and '2026-01-14')  (cost=240118 rows=533596) (actual time=0.984..205 rows=249343 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=555e-6..573e-6 rows=1 loops=100)
```

**IGNORE INDEX (x_date): table scan | 14 days (7.1% of rows)**

```
-> Limit: 100 row(s)  (cost=701962 rows=100) (actual time=811..811 rows=100 loops=1)
    -> Nested loop inner join  (cost=701962 rows=3.47e+6) (actual time=811..811 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=351548 rows=3.47e+6) (actual time=811..811 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.flight_date between '2026-01-01' and '2026-01-14') and (f.dep_delay >= 15))  (cost=351548 rows=3.47e+6) (actual time=0.228..811 rows=2476 loops=1)
                -> Table scan on f  (cost=351548 rows=3.47e+6) (actual time=0.18..712 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=580e-6..595e-6 rows=1 loops=100)
```

**optimizer's choice | 30 days (15.2% of rows)**

```
-> Limit: 100 row(s)  (cost=707999 rows=100) (actual time=832..832 rows=100 loops=1)
    -> Nested loop inner join  (cost=707999 rows=3.47e+6) (actual time=831..832 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=351548 rows=3.47e+6) (actual time=831..831 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.flight_date between '2026-01-01' and '2026-01-30') and (f.dep_delay >= 15))  (cost=351548 rows=3.47e+6) (actual time=0.226..830 rows=6844 loops=1)
                -> Table scan on f  (cost=351548 rows=3.47e+6) (actual time=0.178..729 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=613e-6..627e-6 rows=1 loops=100)
```

**FORCE INDEX (x_date) | 30 days (15.2% of rows)**

```
-> Limit: 100 row(s)  (cost=619853 rows=100) (actual time=458..458 rows=100 loops=1)
    -> Nested loop inner join  (cost=619853 rows=1.11e+6) (actual time=458..458 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=499584 rows=1.11e+6) (actual time=458..458 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.dep_delay >= 15))  (cost=499584 rows=1.11e+6) (actual time=1.01..456 rows=6844 loops=1)
                -> Index range scan on f using x_date over ('2026-01-01' <= flight_date <= '2026-01-30'), with index condition: (f.flight_date between '2026-01-01' and '2026-01-30')  (cost=499584 rows=1.11e+6) (actual time=1..443 rows=528507 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=613e-6..630e-6 rows=1 loops=100)
```

**IGNORE INDEX (x_date): table scan | 30 days (15.2% of rows)**

```
-> Limit: 100 row(s)  (cost=701962 rows=100) (actual time=832..832 rows=100 loops=1)
    -> Nested loop inner join  (cost=701962 rows=3.47e+6) (actual time=832..832 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=351548 rows=3.47e+6) (actual time=832..832 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.flight_date between '2026-01-01' and '2026-01-30') and (f.dep_delay >= 15))  (cost=351548 rows=3.47e+6) (actual time=0.237..830 rows=6844 loops=1)
                -> Table scan on f  (cost=351548 rows=3.47e+6) (actual time=0.19..731 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=585e-6..599e-6 rows=1 loops=100)
```

**optimizer's choice | 45 days (22.8% of rows)**

```
-> Limit: 100 row(s)  (cost=712862 rows=100) (actual time=844..844 rows=100 loops=1)
    -> Nested loop inner join  (cost=712862 rows=3.47e+6) (actual time=844..844 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=351548 rows=3.47e+6) (actual time=844..844 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.flight_date between '2026-01-01' and '2026-02-14') and (f.dep_delay >= 15))  (cost=351548 rows=3.47e+6) (actual time=0.234..841 rows=9479 loops=1)
                -> Table scan on f  (cost=351548 rows=3.47e+6) (actual time=0.189..740 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=604e-6..622e-6 rows=1 loops=100)
```

**FORCE INDEX (x_date) | 45 days (22.8% of rows)**

```
-> Limit: 100 row(s)  (cost=945744 rows=100) (actual time=690..690 rows=100 loops=1)
    -> Nested loop inner join  (cost=945744 rows=1.69e+6) (actual time=690..690 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=762243 rows=1.69e+6) (actual time=690..690 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.dep_delay >= 15))  (cost=762243 rows=1.69e+6) (actual time=1.08..687 rows=9479 loops=1)
                -> Index range scan on f using x_date over ('2026-01-01' <= flight_date <= '2026-02-14'), with index condition: (f.flight_date between '2026-01-01' and '2026-02-14')  (cost=762243 rows=1.69e+6) (actual time=1.07..668 rows=793908 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=645e-6..660e-6 rows=1 loops=100)
```

**IGNORE INDEX (x_date): table scan | 45 days (22.8% of rows)**

```
-> Limit: 100 row(s)  (cost=701962 rows=100) (actual time=820..820 rows=100 loops=1)
    -> Nested loop inner join  (cost=701962 rows=3.47e+6) (actual time=820..820 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=351548 rows=3.47e+6) (actual time=820..820 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.flight_date between '2026-01-01' and '2026-02-14') and (f.dep_delay >= 15))  (cost=351548 rows=3.47e+6) (actual time=0.25..818 rows=9479 loops=1)
                -> Table scan on f  (cost=351548 rows=3.47e+6) (actual time=0.202..716 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=614e-6..631e-6 rows=1 loops=100)
```

**optimizer's choice | 60 days (30.9% of rows)**

```
-> Limit: 100 row(s)  (cost=713213 rows=100) (actual time=839..839 rows=100 loops=1)
    -> Nested loop inner join  (cost=713213 rows=3.47e+6) (actual time=839..839 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=351548 rows=3.47e+6) (actual time=839..839 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.flight_date between '2026-01-01' and '2026-03-01') and (f.dep_delay >= 15))  (cost=351548 rows=3.47e+6) (actual time=0.239..836 rows=12991 loops=1)
                -> Table scan on f  (cost=351548 rows=3.47e+6) (actual time=0.19..735 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=650e-6..666e-6 rows=1 loops=100)
```

**FORCE INDEX (x_date) | 60 days (30.9% of rows)**

```
-> Limit: 100 row(s)  (cost=969265 rows=100) (actual time=921..921 rows=100 loops=1)
    -> Nested loop inner join  (cost=969265 rows=1.74e+6) (actual time=921..921 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=781200 rows=1.74e+6) (actual time=921..921 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.dep_delay >= 15))  (cost=781200 rows=1.74e+6) (actual time=1.07..918 rows=12991 loops=1)
                -> Index range scan on f using x_date over ('2026-01-01' <= flight_date <= '2026-03-01'), with index condition: (f.flight_date between '2026-01-01' and '2026-03-01')  (cost=781200 rows=1.74e+6) (actual time=1.06..893 rows=1.08e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=681e-6..700e-6 rows=1 loops=100)
```

**IGNORE INDEX (x_date): table scan | 60 days (30.9% of rows)**

```
-> Limit: 100 row(s)  (cost=701962 rows=100) (actual time=811..811 rows=100 loops=1)
    -> Nested loop inner join  (cost=701962 rows=3.47e+6) (actual time=811..811 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=351548 rows=3.47e+6) (actual time=811..811 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.flight_date between '2026-01-01' and '2026-03-01') and (f.dep_delay >= 15))  (cost=351548 rows=3.47e+6) (actual time=0.224..808 rows=12991 loops=1)
                -> Table scan on f  (cost=351548 rows=3.47e+6) (actual time=0.177..708 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=614e-6..630e-6 rows=1 loops=100)
```

**optimizer's choice | 90 days (47.9% of rows)**

```
-> Limit: 100 row(s)  (cost=713213 rows=100) (actual time=832..832 rows=100 loops=1)
    -> Nested loop inner join  (cost=713213 rows=3.47e+6) (actual time=832..832 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=351548 rows=3.47e+6) (actual time=832..832 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.flight_date between '2026-01-01' and '2026-03-31') and (f.dep_delay >= 15))  (cost=351548 rows=3.47e+6) (actual time=0.237..827 rows=21961 loops=1)
                -> Table scan on f  (cost=351548 rows=3.47e+6) (actual time=0.19..728 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=605e-6..618e-6 rows=1 loops=100)
```

**FORCE INDEX (x_date) | 90 days (47.9% of rows)**

```
-> Limit: 100 row(s)  (cost=969265 rows=100) (actual time=1439..1439 rows=100 loops=1)
    -> Nested loop inner join  (cost=969265 rows=1.74e+6) (actual time=1439..1439 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=781200 rows=1.74e+6) (actual time=1439..1439 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.dep_delay >= 15))  (cost=781200 rows=1.74e+6) (actual time=1.12..1433 rows=21961 loops=1)
                -> Index range scan on f using x_date over ('2026-01-01' <= flight_date <= '2026-03-31'), with index condition: (f.flight_date between '2026-01-01' and '2026-03-31')  (cost=781200 rows=1.74e+6) (actual time=1.11..1393 rows=1.67e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=605e-6..620e-6 rows=1 loops=100)
```

**IGNORE INDEX (x_date): table scan | 90 days (47.9% of rows)**

```
-> Limit: 100 row(s)  (cost=701962 rows=100) (actual time=825..825 rows=100 loops=1)
    -> Nested loop inner join  (cost=701962 rows=3.47e+6) (actual time=825..825 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=351548 rows=3.47e+6) (actual time=825..825 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.flight_date between '2026-01-01' and '2026-03-31') and (f.dep_delay >= 15))  (cost=351548 rows=3.47e+6) (actual time=0.234..820 rows=21961 loops=1)
                -> Table scan on f  (cost=351548 rows=3.47e+6) (actual time=0.186..718 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=597e-6..610e-6 rows=1 loops=100)
```

**optimizer's choice | 181 days (100.0% of rows)**

```
-> Limit: 100 row(s)  (cost=713213 rows=100) (actual time=827..827 rows=100 loops=1)
    -> Nested loop inner join  (cost=713213 rows=3.47e+6) (actual time=827..827 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=351548 rows=3.47e+6) (actual time=827..827 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.flight_date between '2026-01-01' and '2026-06-30') and (f.dep_delay >= 15))  (cost=351548 rows=3.47e+6) (actual time=0.227..815 rows=46394 loops=1)
                -> Table scan on f  (cost=351548 rows=3.47e+6) (actual time=0.18..714 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=600e-6..613e-6 rows=1 loops=100)
```

**FORCE INDEX (x_date) | 181 days (100.0% of rows)**

```
-> Limit: 100 row(s)  (cost=969265 rows=100) (actual time=3002..3002 rows=100 loops=1)
    -> Nested loop inner join  (cost=969265 rows=1.74e+6) (actual time=3002..3002 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=781200 rows=1.74e+6) (actual time=3002..3002 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.dep_delay >= 15))  (cost=781200 rows=1.74e+6) (actual time=1.08..2991 rows=46394 loops=1)
                -> Index range scan on f using x_date over ('2026-01-01' <= flight_date <= '2026-06-30'), with index condition: (f.flight_date between '2026-01-01' and '2026-06-30')  (cost=781200 rows=1.74e+6) (actual time=1.07..2909 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=756e-6..769e-6 rows=1 loops=100)
```

**IGNORE INDEX (x_date): table scan | 181 days (100.0% of rows)**

```
-> Limit: 100 row(s)  (cost=701962 rows=100) (actual time=836..836 rows=100 loops=1)
    -> Nested loop inner join  (cost=701962 rows=3.47e+6) (actual time=836..836 rows=100 loops=1)
        -> Sort: f.dep_delay DESC  (cost=351548 rows=3.47e+6) (actual time=836..836 rows=100 loops=1)
            -> Filter: ((f.origin_id = 13930) and (f.flight_date between '2026-01-01' and '2026-06-30') and (f.dep_delay >= 15))  (cost=351548 rows=3.47e+6) (actual time=0.233..826 rows=46394 loops=1)
                -> Table scan on f  (cost=351548 rows=3.47e+6) (actual time=0.186..724 rows=3.49e+6 loops=1)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=602e-6..616e-6 rows=1 loops=100)
```

</details>


## F2

| design        | condition                                    | flight_access       |   est_rows | extra                                 |   median_ms |   sort_merge_passes_per_run | priority_queue   |
|:--------------|:---------------------------------------------|:--------------------|-----------:|:--------------------------------------|------------:|----------------------------:|:-----------------|
| no index      | LIMIT 10                                     | ALL / -             |    3472000 | Using where; Using filesort           |      832    |                           4 | False            |
| no index      | LIMIT 10, flight table only (no joins)       | ALL / -             |    3472000 | Using where; Using filesort           |      709    |                           0 | True             |
| no index      | no LIMIT (sort all 129,046 rows of the week) | ALL / -             |    3472000 | Using where; Using filesort           |      981    |                           4 |                  |
| (arr_delay)   | LIMIT 10                                     | index / x_arr_delay |         10 | Using where; Backward index scan      |        0.19 |                           0 |                  |
| (arr_delay)   | LIMIT 10, flight table only (no joins)       | index / x_arr_delay |         10 | Using where; Backward index scan      |        0.17 |                           0 |                  |
| (arr_delay)   | no LIMIT (sort all 129,046 rows of the week) | ALL / -             |    3472866 | Using where; Using filesort           |      970    |                           4 |                  |
| (flight_date) | LIMIT 10                                     | range / x_date      |     261542 | Using index condition; Using filesort |      128    |                           4 | False            |
| (flight_date) | LIMIT 10, flight table only (no joins)       | range / x_date      |     261542 | Using index condition; Using filesort |       97.7  |                           0 | True             |
| (flight_date) | no LIMIT (sort all 129,046 rows of the week) | range / x_date      |     261542 | Using index condition; Using filesort |      266    |                           4 |                  |

<details><summary>EXPLAIN ANALYZE plans</summary>


**no index | LIMIT 10**

```
-> Limit: 10 row(s)  (cost=1.24e+6 rows=10) (actual time=832..832 rows=10 loops=1)
    -> Nested loop inner join  (cost=1.24e+6 rows=3.47e+6) (actual time=832..832 rows=10 loops=1)
        -> Nested loop inner join  (cost=795173 rows=3.47e+6) (actual time=832..832 rows=10 loops=1)
            -> Sort: f.arr_delay DESC  (cost=351548 rows=3.47e+6) (actual time=832..832 rows=10 loops=1)
                -> Filter: ((f.flight_date >= DATE'2026-01-01') and (f.flight_date < DATE'2026-01-08'))  (cost=351548 rows=3.47e+6) (actual time=0.149..803 rows=129046 loops=1)
                    -> Table scan on f  (cost=351548 rows=3.47e+6) (actual time=0.149..662 rows=3.49e+6 loops=1)
            -> Single-row index lookup on o using PRIMARY (airport_id=f.origin_id)  (cost=0.25 rows=1) (actual time=0.00163..0.00164 rows=1 loops=10)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=600e-6..608e-6 rows=1 loops=10)
```

**no index | LIMIT 10, flight table only (no joins)**

```
-> Limit: 10 row(s)  (cost=351548 rows=10) (actual time=709..709 rows=10 loops=1)
    -> Sort: f.arr_delay DESC, limit input to 10 row(s) per chunk  (cost=351548 rows=3.47e+6) (actual time=709..709 rows=10 loops=1)
        -> Filter: ((f.flight_date >= DATE'2026-01-01') and (f.flight_date < DATE'2026-01-08'))  (cost=351548 rows=3.47e+6) (actual time=0.145..704 rows=129046 loops=1)
            -> Table scan on f  (cost=351548 rows=3.47e+6) (actual time=0.144..569 rows=3.49e+6 loops=1)
```

**no index | no LIMIT (sort all 129,046 rows of the week)**

```
-> Nested loop inner join  (cost=1.24e+6 rows=3.47e+6) (actual time=827..963 rows=129046 loops=1)
    -> Nested loop inner join  (cost=795173 rows=3.47e+6) (actual time=827..895 rows=129046 loops=1)
        -> Sort: f.arr_delay DESC  (cost=351548 rows=3.47e+6) (actual time=827..830 rows=129046 loops=1)
            -> Filter: ((f.flight_date >= DATE'2026-01-01') and (f.flight_date < DATE'2026-01-08'))  (cost=351548 rows=3.47e+6) (actual time=0.161..798 rows=129046 loops=1)
                -> Table scan on f  (cost=351548 rows=3.47e+6) (actual time=0.161..663 rows=3.49e+6 loops=1)
        -> Single-row index lookup on o using PRIMARY (airport_id=f.origin_id)  (cost=0.25 rows=1) (actual time=405e-6..421e-6 rows=1 loops=129046)
    -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=439e-6..455e-6 rows=1 loops=129046)
```

**(arr_delay) | LIMIT 10**

```
-> Limit: 10 row(s)  (cost=192900 rows=1.11) (actual time=0.0135..0.19 rows=10 loops=1)
    -> Nested loop inner join  (cost=192900 rows=1.11) (actual time=0.0134..0.19 rows=10 loops=1)
        -> Nested loop inner join  (cost=96450 rows=1.11) (actual time=0.0126..0.185 rows=10 loops=1)
            -> Filter: ((f.flight_date >= DATE'2026-01-01') and (f.flight_date < DATE'2026-01-08'))  (cost=0.901 rows=1.11) (actual time=0.0115..0.178 rows=10 loops=1)
                -> Index scan on f using x_arr_delay (reverse)  (cost=0.901 rows=10) (actual time=0.0102..0.169 rows=207 loops=1)
            -> Single-row index lookup on o using PRIMARY (airport_id=f.origin_id)  (cost=0.25 rows=1) (actual time=567e-6..571e-6 rows=1 loops=10)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=442e-6..442e-6 rows=1 loops=10)
```

**(arr_delay) | LIMIT 10, flight table only (no joins)**

```
-> Limit: 10 row(s)  (cost=0.901 rows=1.11) (actual time=0.0109..0.172 rows=10 loops=1)
    -> Filter: ((f.flight_date >= DATE'2026-01-01') and (f.flight_date < DATE'2026-01-08'))  (cost=0.901 rows=1.11) (actual time=0.0109..0.172 rows=10 loops=1)
        -> Index scan on f using x_arr_delay (reverse)  (cost=0.901 rows=10) (actual time=0.00971..0.163 rows=207 loops=1)
```

**(arr_delay) | no LIMIT (sort all 129,046 rows of the week)**

```
-> Nested loop inner join  (cost=1.24e+6 rows=3.47e+6) (actual time=834..970 rows=129046 loops=1)
    -> Nested loop inner join  (cost=795371 rows=3.47e+6) (actual time=834..901 rows=129046 loops=1)
        -> Sort: f.arr_delay DESC  (cost=351635 rows=3.47e+6) (actual time=834..837 rows=129046 loops=1)
            -> Filter: ((f.flight_date >= DATE'2026-01-01') and (f.flight_date < DATE'2026-01-08'))  (cost=351635 rows=3.47e+6) (actual time=0.175..804 rows=129046 loops=1)
                -> Table scan on f  (cost=351635 rows=3.47e+6) (actual time=0.174..664 rows=3.49e+6 loops=1)
        -> Single-row index lookup on o using PRIMARY (airport_id=f.origin_id)  (cost=0.25 rows=1) (actual time=408e-6..423e-6 rows=1 loops=129046)
    -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=441e-6..457e-6 rows=1 loops=129046)
```

**(flight_date) | LIMIT 10**

```
-> Limit: 10 row(s)  (cost=300774 rows=10) (actual time=128..128 rows=10 loops=1)
    -> Nested loop inner join  (cost=300774 rows=261542) (actual time=128..128 rows=10 loops=1)
        -> Nested loop inner join  (cost=209234 rows=261542) (actual time=128..128 rows=10 loops=1)
            -> Sort: f.arr_delay DESC  (cost=117694 rows=261542) (actual time=128..128 rows=10 loops=1)
                -> Index range scan on f using x_date over ('2026-01-01' <= flight_date < '2026-01-08'), with index condition: ((f.flight_date >= DATE'2026-01-01') and (f.flight_date < DATE'2026-01-08'))  (cost=117694 rows=261542) (actual time=0.936..97.5 rows=129046 loops=1)
            -> Single-row index lookup on o using PRIMARY (airport_id=f.origin_id)  (cost=0.25 rows=1) (actual time=0.00114..0.00115 rows=1 loops=10)
        -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=608e-6..625e-6 rows=1 loops=10)
```

**(flight_date) | LIMIT 10, flight table only (no joins)**

```
-> Limit: 10 row(s)  (cost=117694 rows=10) (actual time=98.2..98.2 rows=10 loops=1)
    -> Sort: f.arr_delay DESC, limit input to 10 row(s) per chunk  (cost=117694 rows=261542) (actual time=98.2..98.2 rows=10 loops=1)
        -> Index range scan on f using x_date over ('2026-01-01' <= flight_date < '2026-01-08'), with index condition: ((f.flight_date >= DATE'2026-01-01') and (f.flight_date < DATE'2026-01-08'))  (cost=117694 rows=261542) (actual time=0.789..92.3 rows=129046 loops=1)
```

**(flight_date) | no LIMIT (sort all 129,046 rows of the week)**

```
-> Nested loop inner join  (cost=300774 rows=261542) (actual time=127..264 rows=129046 loops=1)
    -> Nested loop inner join  (cost=209234 rows=261542) (actual time=127..195 rows=129046 loops=1)
        -> Sort: f.arr_delay DESC  (cost=117694 rows=261542) (actual time=127..131 rows=129046 loops=1)
            -> Index range scan on f using x_date over ('2026-01-01' <= flight_date < '2026-01-08'), with index condition: ((f.flight_date >= DATE'2026-01-01') and (f.flight_date < DATE'2026-01-08'))  (cost=117694 rows=261542) (actual time=0.981..98.5 rows=129046 loops=1)
        -> Single-row index lookup on o using PRIMARY (airport_id=f.origin_id)  (cost=0.25 rows=1) (actual time=409e-6..424e-6 rows=1 loops=129046)
    -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=443e-6..458e-6 rows=1 loops=129046)
```

</details>


## F2-sort

| design                     | condition               | flight_access   |   est_rows | extra                       |   median_ms |   sort_merge_passes_per_run |
|:---------------------------|:------------------------|:----------------|-----------:|:----------------------------|------------:|----------------------------:|
| sort_buffer_size = 32 KB   | no LIMIT (129,046 rows) | ALL / -         |    3476333 | Using where; Using filesort |         969 |                          25 |
| sort_buffer_size = 256 KB  | no LIMIT (129,046 rows) | ALL / -         |    3476333 | Using where; Using filesort |         977 |                           4 |
| sort_buffer_size = 1024 KB | no LIMIT (129,046 rows) | ALL / -         |    3476333 | Using where; Using filesort |         969 |                           1 |
| sort_buffer_size = 8192 KB | no LIMIT (129,046 rows) | ALL / -         |    3476333 | Using where; Using filesort |         991 |                           0 |

<details><summary>EXPLAIN ANALYZE plans</summary>


**sort_buffer_size = 32 KB | no LIMIT (129,046 rows)**

```
-> Nested loop inner join  (cost=1.24e+6 rows=3.48e+6) (actual time=827..965 rows=129046 loops=1)
    -> Nested loop inner join  (cost=796160 rows=3.48e+6) (actual time=827..896 rows=129046 loops=1)
        -> Sort: f.arr_delay DESC  (cost=351982 rows=3.48e+6) (actual time=827..830 rows=129046 loops=1)
            -> Filter: ((f.flight_date >= DATE'2026-01-01') and (f.flight_date < DATE'2026-01-08'))  (cost=351982 rows=3.48e+6) (actual time=0.164..798 rows=129046 loops=1)
                -> Table scan on f  (cost=351982 rows=3.48e+6) (actual time=0.163..660 rows=3.49e+6 loops=1)
        -> Single-row index lookup on o using PRIMARY (airport_id=f.origin_id)  (cost=0.25 rows=1) (actual time=413e-6..429e-6 rows=1 loops=129046)
    -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=446e-6..462e-6 rows=1 loops=129046)
```

**sort_buffer_size = 256 KB | no LIMIT (129,046 rows)**

```
-> Nested loop inner join  (cost=1.24e+6 rows=3.48e+6) (actual time=842..977 rows=129046 loops=1)
    -> Nested loop inner join  (cost=796160 rows=3.48e+6) (actual time=842..909 rows=129046 loops=1)
        -> Sort: f.arr_delay DESC  (cost=351982 rows=3.48e+6) (actual time=842..845 rows=129046 loops=1)
            -> Filter: ((f.flight_date >= DATE'2026-01-01') and (f.flight_date < DATE'2026-01-08'))  (cost=351982 rows=3.48e+6) (actual time=0.164..812 rows=129046 loops=1)
                -> Table scan on f  (cost=351982 rows=3.48e+6) (actual time=0.163..671 rows=3.49e+6 loops=1)
        -> Single-row index lookup on o using PRIMARY (airport_id=f.origin_id)  (cost=0.25 rows=1) (actual time=402e-6..418e-6 rows=1 loops=129046)
    -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=435e-6..451e-6 rows=1 loops=129046)
```

**sort_buffer_size = 1024 KB | no LIMIT (129,046 rows)**

```
-> Nested loop inner join  (cost=1.24e+6 rows=3.48e+6) (actual time=830..966 rows=129046 loops=1)
    -> Nested loop inner join  (cost=796160 rows=3.48e+6) (actual time=830..898 rows=129046 loops=1)
        -> Sort: f.arr_delay DESC  (cost=351982 rows=3.48e+6) (actual time=830..833 rows=129046 loops=1)
            -> Filter: ((f.flight_date >= DATE'2026-01-01') and (f.flight_date < DATE'2026-01-08'))  (cost=351982 rows=3.48e+6) (actual time=0.166..803 rows=129046 loops=1)
                -> Table scan on f  (cost=351982 rows=3.48e+6) (actual time=0.165..665 rows=3.49e+6 loops=1)
        -> Single-row index lookup on o using PRIMARY (airport_id=f.origin_id)  (cost=0.25 rows=1) (actual time=408e-6..424e-6 rows=1 loops=129046)
    -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=441e-6..457e-6 rows=1 loops=129046)
```

**sort_buffer_size = 8192 KB | no LIMIT (129,046 rows)**

```
-> Nested loop inner join  (cost=1.24e+6 rows=3.48e+6) (actual time=847..982 rows=129046 loops=1)
    -> Nested loop inner join  (cost=796160 rows=3.48e+6) (actual time=847..913 rows=129046 loops=1)
        -> Sort: f.arr_delay DESC  (cost=351982 rows=3.48e+6) (actual time=847..849 rows=129046 loops=1)
            -> Filter: ((f.flight_date >= DATE'2026-01-01') and (f.flight_date < DATE'2026-01-08'))  (cost=351982 rows=3.48e+6) (actual time=0.175..824 rows=129046 loops=1)
                -> Table scan on f  (cost=351982 rows=3.48e+6) (actual time=0.175..687 rows=3.49e+6 loops=1)
        -> Single-row index lookup on o using PRIMARY (airport_id=f.origin_id)  (cost=0.25 rows=1) (actual time=406e-6..421e-6 rows=1 loops=129046)
    -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=440e-6..456e-6 rows=1 loops=129046)
```

</details>


## F3

| design                                       | condition                            | weather_access   |   est_rows | extra                           |   median_ms |
|:---------------------------------------------|:-------------------------------------|:-----------------|-----------:|:--------------------------------|------------:|
| weather_hourly PK (airport_id, obs_hour_utc) | 7 days                               | eq_ref / PRIMARY |          1 |                                 |        1363 |
| weather_hourly PK (airport_id, obs_hour_utc) | all months                           | eq_ref / PRIMARY |          1 |                                 |        8106 |
| copy of weather_hourly with no index         | 7 days                               | ALL / -          |    1567020 | Using temporary; Using filesort |        2044 |
| copy of weather_hourly with no index         | all months                           | ALL / -          |    1567020 | Using temporary; Using filesort |        7376 |
| copy of weather_hourly with no index         | all months, join_buffer_size = 32 MB | ALL / -          |    1567020 | Using temporary; Using filesort |        6462 |

<details><summary>EXPLAIN ANALYZE plans</summary>


**weather_hourly PK (airport_id, obs_hour_utc) | 7 days**

```
-> Sort: flight_group  (actual time=1370..1370 rows=3 loops=1)
    -> Table scan on <temporary>  (actual time=1370..1370 rows=3 loops=1)
        -> Aggregate using temporary table  (actual time=1370..1370 rows=3 loops=1)
            -> Nested loop inner join  (cost=353986 rows=3855) (actual time=0.156..1312 rows=126993 loops=1)
                -> Nested loop left join  (cost=352637 rows=3855) (actual time=0.153..1194 rows=126993 loops=1)
                    -> Filter: ((f.diverted = 0) and (f.cancelled = 0) and (f.flight_date between '2026-01-01' and '2026-01-07'))  (cost=351288 rows=3855) (actual time=0.149..1115 rows=126993 loops=1)
                        -> Table scan on f  (cost=351288 rows=3.47e+6) (actual time=0.148..649 rows=3.49e+6 loops=1)
                    -> Single-row index lookup on c using PRIMARY (flight_id=f.flight_id)  (cost=0.25 rows=1) (actual time=549e-6..552e-6 rows=0.238 loops=126993)
                -> Single-row index lookup on w using PRIMARY (airport_id=f.origin_id, obs_hour_utc=f.dep_hour_utc)  (cost=0.25 rows=1) (actual time=836e-6..853e-6 rows=1 loops=126993)
```

**weather_hourly PK (airport_id, obs_hour_utc) | all months**

```
-> Sort: flight_group  (actual time=8106..8106 rows=3 loops=1)
    -> Table scan on <temporary>  (actual time=8106..8106 rows=3 loops=1)
        -> Aggregate using temporary table  (actual time=8106..8106 rows=3 loops=1)
            -> Nested loop inner join  (cost=353986 rows=3855) (actual time=0.442..6567 rows=3.4e+6 loops=1)
                -> Nested loop left join  (cost=352637 rows=3855) (actual time=0.436..3433 rows=3.4e+6 loops=1)
                    -> Filter: ((f.diverted = 0) and (f.cancelled = 0) and (f.flight_date between '2026-01-01' and '2026-06-30'))  (cost=351288 rows=3855) (actual time=0.427..1340 rows=3.4e+6 loops=1)
                        -> Table scan on f  (cost=351288 rows=3.47e+6) (actual time=0.426..789 rows=3.49e+6 loops=1)
                    -> Single-row index lookup on c using PRIMARY (flight_id=f.flight_id)  (cost=0.25 rows=1) (actual time=546e-6..550e-6 rows=0.221 loops=3.4e+6)
                -> Single-row index lookup on w using PRIMARY (airport_id=f.origin_id, obs_hour_utc=f.dep_hour_utc)  (cost=0.25 rows=1) (actual time=828e-6..844e-6 rows=1 loops=3.4e+6)
```

**copy of weather_hourly with no index | 7 days**

```
-> Sort: flight_group  (actual time=2044..2044 rows=3 loops=1)
    -> Table scan on <temporary>  (actual time=2044..2044 rows=3 loops=1)
        -> Aggregate using temporary table  (actual time=2044..2044 rows=3 loops=1)
            -> Nested loop left join  (cost=42.6e+6 rows=0.493) (actual time=521..1988 rows=126993 loops=1)
                -> Inner hash join (f.dep_hour_utc = w.obs_hour_utc), (f.origin_id = w.airport_id)  (cost=42.6e+6 rows=0.493) (actual time=521..1903 rows=126993 loops=1)
                    -> Filter: ((f.diverted = 0) and (f.cancelled = 0) and (f.flight_date between '2026-01-01' and '2026-01-07'))  (cost=27 rows=1.04) (actual time=0.164..1208 rows=126993 loops=1)
                        -> Table scan on f  (cost=27 rows=3.47e+6) (actual time=0.161..645 rows=3.49e+6 loops=1)
                    -> Hash
                        -> Table scan on w  (cost=158040 rows=1.57e+6) (actual time=0.00558..317 rows=1.57e+6 loops=1)
                -> Single-row index lookup on c using PRIMARY (flight_id=f.flight_id)  (cost=221e-9 rows=1) (actual time=605e-6..609e-6 rows=0.238 loops=126993)
```

**copy of weather_hourly with no index | all months**

```
-> Sort: flight_group  (actual time=7376..7376 rows=3 loops=1)
    -> Table scan on <temporary>  (actual time=7376..7376 rows=3 loops=1)
        -> Aggregate using temporary table  (actual time=7376..7376 rows=3 loops=1)
            -> Nested loop left join  (cost=42.6e+6 rows=0.493) (actual time=588..5896 rows=3.4e+6 loops=1)
                -> Inner hash join (f.dep_hour_utc = w.obs_hour_utc), (f.origin_id = w.airport_id)  (cost=42.6e+6 rows=0.493) (actual time=588..3452 rows=3.4e+6 loops=1)
                    -> Filter: ((f.diverted = 0) and (f.cancelled = 0) and (f.flight_date between '2026-01-01' and '2026-06-30'))  (cost=27 rows=1.04) (actual time=0.16..1306 rows=3.4e+6 loops=1)
                        -> Table scan on f  (cost=27 rows=3.47e+6) (actual time=0.156..670 rows=3.49e+6 loops=1)
                    -> Hash
                        -> Table scan on w  (cost=158040 rows=1.57e+6) (actual time=0.0206..338 rows=1.57e+6 loops=1)
                -> Single-row index lookup on c using PRIMARY (flight_id=f.flight_id)  (cost=221e-9 rows=1) (actual time=650e-6..654e-6 rows=0.221 loops=3.4e+6)
```

**copy of weather_hourly with no index | all months, join_buffer_size = 32 MB**

```
-> Sort: flight_group  (actual time=6462..6462 rows=3 loops=1)
    -> Table scan on <temporary>  (actual time=6462..6462 rows=3 loops=1)
        -> Aggregate using temporary table  (actual time=6462..6462 rows=3 loops=1)
            -> Nested loop left join  (cost=1e+6 rows=0.493) (actual time=461..4964 rows=3.4e+6 loops=1)
                -> Inner hash join (f.dep_hour_utc = w.obs_hour_utc), (f.origin_id = w.airport_id)  (cost=1e+6 rows=0.493) (actual time=461..2884 rows=3.4e+6 loops=1)
                    -> Filter: ((f.diverted = 0) and (f.cancelled = 0) and (f.flight_date between '2026-01-01' and '2026-06-30'))  (cost=0.433 rows=1.04) (actual time=0.166..1351 rows=3.4e+6 loops=1)
                        -> Table scan on f  (cost=0.433 rows=3.47e+6) (actual time=0.162..711 rows=3.49e+6 loops=1)
                    -> Hash
                        -> Table scan on w  (cost=158040 rows=1.57e+6) (actual time=0.0289..326 rows=1.57e+6 loops=1)
                -> Single-row index lookup on c using PRIMARY (flight_id=f.flight_id)  (cost=221e-9 rows=1) (actual time=542e-6..546e-6 rows=0.221 loops=3.4e+6)
```

</details>


## F4

| design                                                                                                       | condition               | flight_access        |   est_rows | extra                       |   median_ms |
|:-------------------------------------------------------------------------------------------------------------|:------------------------|:---------------------|-----------:|:----------------------------|------------:|
| no index                                                                                                     | tail N479AS, 2026-01-10 | ALL / -              |    3473733 | Using where; Using filesort |     1040    |
| (tail_number)                                                                                                | tail N479AS, 2026-01-10 | ref / x_tail         |       1377 | Using where; Using filesort |        5.09 |
| (tail_number, sched_dep_utc)                                                                                 | tail N479AS, 2026-01-10 | range / x_tail_dep   |         14 | Using index condition       |        0.12 |
| covering (tail_number, sched_dep_utc, carrier_code, flight_number, origin_id, dest_id, dep_delay, arr_delay) | tail N479AS, 2026-01-10 | range / x_tail_cover |         14 | Using where; Using index    |        0.03 |

<details><summary>EXPLAIN ANALYZE plans</summary>


**no index | tail N479AS, 2026-01-10**

```
-> Nested loop inner join  (cost=1.07e+6 rows=3.47e+6) (actual time=934..934 rows=14 loops=1)
    -> Nested loop inner join  (cost=708742 rows=3.47e+6) (actual time=934..934 rows=14 loops=1)
        -> Sort: f.sched_dep_utc  (cost=351722 rows=3.47e+6) (actual time=934..934 rows=14 loops=1)
            -> Filter: ((f.tail_number = 'N479AS') and (f.sched_dep_utc >= TIMESTAMP'2026-01-10 00:00:00') and (f.sched_dep_utc < TIMESTAMP'2026-01-11 00:00:00'))  (cost=351722 rows=3.47e+6) (actual time=23.5..934 rows=14 loops=1)
                -> Table scan on f  (cost=351722 rows=3.47e+6) (actual time=0.244..813 rows=3.49e+6 loops=1)
        -> Single-row index lookup on o using PRIMARY (airport_id=f.origin_id)  (cost=0.25 rows=1) (actual time=0.00146..0.00148 rows=1 loops=14)
    -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.25 rows=1) (actual time=822e-6..834e-6 rows=1 loops=14)
```

**(tail_number) | tail N479AS, 2026-01-10**

```
-> Nested loop inner join  (cost=711 rows=1377) (actual time=5.02..5.08 rows=14 loops=1)
    -> Nested loop inner join  (cost=535 rows=1377) (actual time=5.02..5.05 rows=14 loops=1)
        -> Sort: f.sched_dep_utc  (cost=360 rows=1377) (actual time=5..5.01 rows=14 loops=1)
            -> Filter: ((f.sched_dep_utc >= TIMESTAMP'2026-01-10 00:00:00') and (f.sched_dep_utc < TIMESTAMP'2026-01-11 00:00:00'))  (cost=360 rows=1377) (actual time=0.446..4.99 rows=14 loops=1)
                -> Index lookup on f using x_tail (tail_number='N479AS')  (cost=360 rows=1377) (actual time=0.433..4.79 rows=1377 loops=1)
        -> Single-row index lookup on o using PRIMARY (airport_id=f.origin_id)  (cost=0.251 rows=1) (actual time=0.00244..0.00248 rows=1 loops=14)
    -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.251 rows=1) (actual time=0.00251..0.00255 rows=1 loops=14)
```

**(tail_number, sched_dep_utc) | tail N479AS, 2026-01-10**

```
-> Nested loop inner join  (cost=16.4 rows=14) (actual time=0.0871..0.123 rows=14 loops=1)
    -> Nested loop inner join  (cost=11.5 rows=14) (actual time=0.0839..0.102 rows=14 loops=1)
        -> Index range scan on f using x_tail_dep over (tail_number = 'N479AS' AND '2026-01-10 00:00:00' <= sched_dep_utc < '2026-01-11 00:00:00'), with index condition: ((f.tail_number = 'N479AS') and (f.sched_dep_utc >= TIMESTAMP'2026-01-10 00:00:00') and (f.sched_dep_utc < TIMESTAMP'2026-01-11 00:00:00'))  (cost=6.56 rows=14) (actual time=0.078..0.082 rows=14 loops=1)
        -> Single-row index lookup on o using PRIMARY (airport_id=f.origin_id)  (cost=0.257 rows=1) (actual time=0.00129..0.00132 rows=1 loops=14)
    -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.257 rows=1) (actual time=0.00127..0.0013 rows=1 loops=14)
```

**covering (tail_number, sched_dep_utc, carrier_code, flight_number, origin_id, dest_id, dep_delay, arr_delay) | tail N479AS, 2026-01-10**

```
-> Nested loop inner join  (cost=13.8 rows=14) (actual time=0.00917..0.0301 rows=14 loops=1)
    -> Nested loop inner join  (cost=8.86 rows=14) (actual time=0.00808..0.02 rows=14 loops=1)
        -> Filter: ((f.tail_number = 'N479AS') and (f.sched_dep_utc >= TIMESTAMP'2026-01-10 00:00:00') and (f.sched_dep_utc < TIMESTAMP'2026-01-11 00:00:00'))  (cost=3.96 rows=14) (actual time=0.00683..0.0103 rows=14 loops=1)
            -> Covering index range scan on f using x_tail_cover over (tail_number = 'N479AS' AND '2026-01-10 00:00:00' <= sched_dep_utc < '2026-01-11 00:00:00')  (cost=3.96 rows=14) (actual time=0.00654..0.00829 rows=14 loops=1)
        -> Single-row index lookup on o using PRIMARY (airport_id=f.origin_id)  (cost=0.257 rows=1) (actual time=575e-6..598e-6 rows=1 loops=14)
    -> Single-row index lookup on d using PRIMARY (airport_id=f.dest_id)  (cost=0.257 rows=1) (actual time=598e-6..616e-6 rows=1 loops=14)
```

</details>
