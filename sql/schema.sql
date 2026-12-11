-- Flight delays and airport weather: relational schema (MySQL 8.x, InnoDB).
-- Baseline physical design. Experimental indexes are added and removed by
-- experiments.py and the app's Index Lab; their names start with x_.

DROP TABLE IF EXISTS flight_delay_cause;
DROP TABLE IF EXISTS weather_hourly;
DROP TABLE IF EXISTS flight;
DROP TABLE IF EXISTS cancellation_reason;
DROP TABLE IF EXISTS airport;
DROP TABLE IF EXISTS carrier;

CREATE TABLE carrier (
  carrier_code   VARCHAR(6)   NOT NULL,          -- BTS Reporting_Airline
  carrier_name   VARCHAR(100) NOT NULL,
  PRIMARY KEY (carrier_code)
) ENGINE=InnoDB;

CREATE TABLE airport (
  airport_id     INT UNSIGNED NOT NULL,          -- BTS AirportID (stable across code changes)
  iata_code      CHAR(3)      NOT NULL,
  name           VARCHAR(100),
  city           VARCHAR(60),
  state          CHAR(2),
  latitude       DECIMAL(9,6),
  longitude      DECIMAL(9,6),
  tz_name        VARCHAR(40)  NOT NULL,          -- tz database name, e.g. America/Los_Angeles
  coord_source   VARCHAR(12)  NOT NULL,          -- openflights | ourairports
  PRIMARY KEY (airport_id),
  KEY idx_airport_iata (iata_code)
) ENGINE=InnoDB;

CREATE TABLE cancellation_reason (
  code           CHAR(1)      NOT NULL,
  description    VARCHAR(40)  NOT NULL,
  PRIMARY KEY (code)
) ENGINE=InnoDB;

CREATE TABLE flight (
  flight_id            INT UNSIGNED NOT NULL AUTO_INCREMENT,
  flight_date          DATE         NOT NULL,     -- local date at origin
  carrier_code         VARCHAR(6)   NOT NULL,
  flight_number        SMALLINT UNSIGNED NOT NULL,
  tail_number          VARCHAR(10),
  origin_id            INT UNSIGNED NOT NULL,
  dest_id              INT UNSIGNED NOT NULL,
  sched_dep_utc        DATETIME     NOT NULL,
  sched_arr_utc        DATETIME     NOT NULL,
  dep_hour_utc         DATETIME     NOT NULL,     -- sched_dep_utc truncated to the hour (weather join key)
  arr_hour_utc         DATETIME     NOT NULL,
  sched_dep_local_hour TINYINT UNSIGNED NOT NULL, -- 0-23, local time at origin
  dep_delay            SMALLINT,                  -- minutes; negative = early; NULL if cancelled
  arr_delay            SMALLINT,                  -- NULL if cancelled or diverted
  cancelled            TINYINT(1)   NOT NULL,
  cancellation_code    CHAR(1),
  diverted             TINYINT(1)   NOT NULL,
  distance             SMALLINT UNSIGNED NOT NULL, -- miles
  PRIMARY KEY (flight_id),
  -- Natural key. carrier_code leads so this index also serves the carrier FK,
  -- and so the baseline has no index that starts with flight_date.
  UNIQUE KEY uq_flight_natural (carrier_code, flight_number, flight_date, origin_id),
  CONSTRAINT fk_flight_carrier FOREIGN KEY (carrier_code)      REFERENCES carrier(carrier_code),
  CONSTRAINT fk_flight_origin  FOREIGN KEY (origin_id)         REFERENCES airport(airport_id),
  CONSTRAINT fk_flight_dest    FOREIGN KEY (dest_id)           REFERENCES airport(airport_id),
  CONSTRAINT fk_flight_cancel  FOREIGN KEY (cancellation_code) REFERENCES cancellation_reason(code)
) ENGINE=InnoDB;

CREATE TABLE flight_delay_cause (
  flight_id          INT UNSIGNED NOT NULL,
  carrier_min        SMALLINT UNSIGNED NOT NULL,
  weather_min        SMALLINT UNSIGNED NOT NULL,
  nas_min            SMALLINT UNSIGNED NOT NULL,
  security_min       SMALLINT UNSIGNED NOT NULL,
  late_aircraft_min  SMALLINT UNSIGNED NOT NULL,
  PRIMARY KEY (flight_id),
  CONSTRAINT fk_cause_flight FOREIGN KEY (flight_id) REFERENCES flight(flight_id)
) ENGINE=InnoDB;

CREATE TABLE weather_hourly (
  airport_id     INT UNSIGNED NOT NULL,
  obs_hour_utc   DATETIME     NOT NULL,
  temp_c         DECIMAL(4,1),
  precip_mm      DECIMAL(5,1),
  snowfall_cm    DECIMAL(5,2),
  wind_kmh       DECIMAL(5,1),
  gust_kmh       DECIMAL(5,1),
  cloud_low_pct  TINYINT UNSIGNED,
  weather_code   TINYINT UNSIGNED,               -- WMO weather interpretation code
  PRIMARY KEY (airport_id, obs_hour_utc),
  CONSTRAINT fk_weather_airport FOREIGN KEY (airport_id) REFERENCES airport(airport_id)
) ENGINE=InnoDB;
