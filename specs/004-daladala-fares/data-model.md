# Data Model: 004-daladala-fares

These are the Phase 1 conventions: UUID ids, `timestamptz` timestamps with default `now()`, and money as `BIGINT` TZS. Migration `0004_daladala` (revision "0004", down_revision "0003") has a full downgrade.

## Changed tables

### journal_entries
`ck_journal_entries_type` becomes `entry_type IN ('DEV_CREDIT','POCKET_TRANSFER','REVERSAL','TOPUP','MEAL_PURCHASE','FARE_PAYMENT','PASS_PURCHASE')`. `ENTRY_TYPES` in `app/models/ledger.py` gains both values.

### devices
| column | type | rules |
| --- | --- | --- |
| kind | text | `ck_devices_kind` becomes `kind IN ('CANTEEN','DALADALA')` |
| vehicle_id | FK vehicles | nullable; `ck_devices_vehicle`: `kind <> 'DALADALA' OR vehicle_id IS NOT NULL` |

### students
| column | type | rules |
| --- | --- | --- |
| transit_daily_ride_cap | INTEGER | nullable; CHECK `> 0` when set; at most 50 (schema) |
| transit_daily_spend_cap | BIGINT | nullable; CHECK `> 0` when set |

Both are set by any linked guardian, and the last write wins.

## New tables

### operators
| column | type | rules |
| --- | --- | --- |
| id | uuid PK | |
| name | text | 1–200 characters; unique |
| kind | text | CHECK `kind IN ('SACCO','OWNER')` |
| created_at | timestamptz | |

### conductors
| column | type | rules |
| --- | --- | --- |
| id | uuid PK | |
| operator_id | FK operators | not null |
| name | text | 1–200 characters |
| phone | text | normalised `+255XXXXXXXXX`; unique (operator_id, phone) |
| created_at | timestamptz | |

### routes
| column | type | rules |
| --- | --- | --- |
| id | uuid PK | |
| operator_id | FK operators | not null |
| latra_code | text | CHECK `latra_code ~ '^[A-Z0-9-]{1,20}$'`; unique (operator_id, latra_code) |
| origin | text | 1–100 characters |
| destination | text | 1–100 characters |
| fare_kind | text | nullable until a fare is set; CHECK `fare_kind IN ('FLAT','STAGE')` |
| pass_price | BIGINT | nullable; CHECK `> 0` when set. With no price, the route offers no pass. |
| active | bool | default true |
| created_at, updated_at | timestamptz | |

### route_stages
| column | type | rules |
| --- | --- | --- |
| id | uuid PK | |
| route_id | FK routes | not null, indexed |
| seq | INTEGER | CHECK `seq >= 1`; unique (route_id, seq) |
| name | text | 1–100 characters; unique (route_id, name) |

Service rules: a route has at least 2 stages and at most 40, numbered 1..N with no gaps. Stage 1 is the origin and stage N the destination. `PUT …/stages` replaces the whole list in one transaction. When the new list is shorter than the highest fare band, the bands stay as they are: rides longer than the top band use the top band anyway.

### fare_bands
| column | type | rules |
| --- | --- | --- |
| route_id | FK routes | PK part |
| stages | INTEGER | PK part; CHECK `stages >= 1` |
| adult_fare | BIGINT | CHECK `> 0` |
| student_fare | BIGINT | CHECK `> 0`; CHECK `student_fare <= adult_fare` |

Service rules: the bands run 1..N with no gaps, and FLAT has exactly one band (stages = 1).

### vehicles
| column | type | rules |
| --- | --- | --- |
| id | uuid PK | |
| operator_id | FK operators | not null |
| plate | text | normalised (upper case, no spaces); CHECK `plate ~ '^[A-Z0-9]{4,10}$'`; unique |
| route_id | FK routes | nullable. The service checks that the route belongs to the same operator. |
| conductor_id | FK conductors | nullable. The service checks the conductor belongs to the same operator. A conductor is on at most one vehicle (partial unique index where not null). |
| active | bool | default true |
| created_at | timestamptz | |

### transit_passes
| column | type | rules |
| --- | --- | --- |
| id | uuid PK | |
| student_id | FK students | not null |
| route_id | FK routes | not null |
| operator_id | FK operators | not null (snapshot of the route's operator) |
| valid_from | date | not null |
| valid_to | date | not null; CHECK `valid_to = valid_from + 6` |
| price | BIGINT | CHECK `> 0` (snapshot) |
| journal_entry_id | FK journal_entries | not null, unique |
| created_at | timestamptz | |

Index on (student_id, route_id, valid_from). The overlap check runs in the service under the student lock.

### rides
| column | type | rules |
| --- | --- | --- |
| id | uuid PK | |
| device_id | FK devices | not null |
| vehicle_id | FK vehicles | not null |
| route_id | FK routes | not null |
| operator_id | FK operators | not null |
| conductor_id | FK conductors | nullable |
| student_id | FK students | not null |
| card_id | FK cards | not null |
| client_ride_id | uuid | unique (device_id, client_ride_id) `uq_rides_device_client` |
| request_hash | text(64) | |
| route_code | text | snapshot |
| boarding_stage | text | snapshot of the stage name |
| alighting_stage | text | nullable (a flat ride without a destination) |
| stages | INTEGER | CHECK `stages >= 1` (1 for a flat ride without a destination) |
| fare | BIGINT | CHECK `fare >= 0` |
| pass_id | FK transit_passes | nullable; CHECK `(pass_id IS NOT NULL) = (fare = 0)` |
| status | text | CHECK `status IN ('POSTED','VOIDED')`, default POSTED |
| journal_entry_id | FK journal_entries | nullable, unique; CHECK `(fare > 0) = (journal_entry_id IS NOT NULL)` |
| void_key | text(100) | nullable; CHECK `(status = 'VOIDED') = (void_key IS NOT NULL)` |
| void_entry_id | FK journal_entries | nullable, unique; CHECK `void_entry_id IS NULL OR status = 'VOIDED'` |
| void_reason | text | ≤ 300 characters |
| created_at, voided_at | timestamptz | |

Indexes: (student_id, created_at), for caps and the guardian view; (card_id, vehicle_id, created_at), for the recent-tap check; (operator_id, created_at), for the admin list.

## Ledger postings

| Entry type | Debit (−) | Credit (+) | Key |
| --- | --- | --- | --- |
| FARE_PAYMENT | STUDENT_TRANSIT of the student | OPERATOR_PAYABLE | `fare:<device_id>:<client_ride_id>` |
| PASS_PURCHASE | STUDENT_TRANSIT of the student | OPERATOR_PAYABLE | `pass:<Idempotency-Key>` |
| REVERSAL (void) | OPERATOR_PAYABLE | STUDENT_TRANSIT | `<Idempotency-Key>` |

## State transitions

- **Ride**: POSTED → VOIDED, at most once. A pass ride is voided without a ledger entry.
- **Device**: ACTIVE → REVOKED, as in 003.
- **Vehicle / route**: active ↔ inactive. An inactive vehicle or route refuses rides with `NO_ROUTE`.

## Test database

`backend/tests/conftest.py` `TABLES` gains `rides, transit_passes, fare_bands, route_stages, vehicles, routes, conductors, operators`. They go at the front of the list, before `sale_items`. A single `TRUNCATE … CASCADE` clears them all, so the order is for readability only.
