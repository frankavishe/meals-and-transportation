# Feature Specification: Daladala Fares

**Feature Branch**: `004-daladala-fares`

**Created**: 2026-12-10

**Status**: Draft

**Input**: User description: "004-daladala-fares: Transit payments on daladala only (no DART/BRT anywhere). Entities: Operator (SACCO or owner), Vehicle (plate number), Route (LATRA route code, origin and destination, ordered stages), FareRule (flat or stage-based fare, student concession per LATRA student fare, optional peak/off-peak), Conductor. A fare engine computes the fare from route + boarding/alighting stage + student concession, with daily caps (trips and amount). A conductor PWA terminal at /terminal/daladala (HMAC-signed device, reusing the 003 device auth, devices.kind extended to DALADALA bound to a vehicle) lets the conductor select route and stage, tap the student's card (Web NFC or simulate), and deduct the TRANSIT pocket only (Meals untouched, pocket separation). Students can also buy a weekly pass from Transit. Fares post a FARE_PAYMENT ledger entry crediting an operator payable; admins can void mistaken fares via reversal. Idempotent per device + client id, safe under concurrency. Milestone: fare engine unit tests across the route/stage matrix and an end-to-end tap on the conductor terminal."

## Clarifications

### Session 2026-12-10

- Q: What happens when a student reaches a daily transit cap? → A: The ride is refused (a spending limit, as with meals), not ridden free.
- Q: What does a weekly pass cover? → A: One route. The price is set per route and the pass is paid to that route's operator.
- Q (from analysis): May the daladala terminal be online-only in this phase, deferring Principle IV (offline-first) to 005? → A: Yes, as in 003; the owner accepted it on 2026-12-10. The terminal must not be used in real service until 005 ships.
- Q (from planning): Who owns a route, given that a pass is paid to the route's operator? → A: Each route belongs to one operator. Several SACCOs on the same LATRA route each have their own route row with the same code.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Conductor collects a student fare with a card tap (Priority: P1)

On a daladala, the conductor's terminal (an Android phone or POS device bound to the vehicle) shows the vehicle's route. The conductor picks the stage where the student boarded and the stage where the student is going. The terminal shows the student fare. The student taps their card or wristband, the terminal shows the student's first name and Transit balance, and the fare is taken from the Transit pocket. The terminal shows a clear "paid" result with the new balance. If the fare cannot be paid, the terminal says why in Swahili or English and nothing is charged.

**Why this priority**: This is the milestone of the phase: money topped up for transport pays for a daladala ride. Everything else supports it.

**Independent Test**: Seed an operator, a vehicle, a route with four stages and a stage-based fare table, and a registered terminal on the vehicle. Credit a student's Transit pocket with 2,000 TZS. Charge a ride from stage 1 to stage 3: Transit falls by the student fare for two stages, Meals is unchanged, and the statement shows one fare payment.

**Acceptance Scenarios**:

1. **Given** a student with Transit = 2,000 and an active card, **When** the conductor charges a ride whose student fare is 300, **Then** Transit = 1,700, Meals is unchanged, the statement shows one fare payment of 300 naming the route, and the terminal shows "paid" with the new balance.
2. **Given** Transit = 100 and a fare of 300, **When** the card is tapped, **Then** the fare is refused for insufficient funds, the Meals pocket is not used, and nothing changes.
3. **Given** a blocked or replaced card, or a card the system does not know, **When** it is tapped, **Then** the fare is refused with the reason and nothing changes.
4. **Given** a stage that is not on the vehicle's route, or boarding and destination stages that are the same, **When** the fare is requested, **Then** it is refused and nothing changes.
5. **Given** the terminal sends the same fare twice (a retry after a network drop), **When** both arrive, **Then** the student is charged once and both answers show the same ride.
6. **Given** a revoked terminal, or a request whose signature does not verify, is too old or is repeated, **When** it arrives, **Then** it is refused and nothing changes.
7. **Given** a desktop browser without card reading, **When** the conductor types a card number into "simulate tap", **Then** the fare works as with a real tap.

---

### User Story 2 - The fare engine computes the right student fare (Priority: P1)

Each route has an ordered list of stages and one fare rule. A flat rule has one adult fare and one student fare for any ride on the route. A stage-based rule has fare bands by the number of stages travelled, each with an adult fare and a student fare. The student pays the student (concession) fare. Rides can go in either direction along the route. The fare engine also applies the student's daily transit caps.

**Why this priority**: A wrong fare is either theft from the guardian or a loss to the operator. The fare engine must be tested across every route and stage combination before money moves.

**Independent Test**: For a route with stages A–B–C–D and bands "1 stage: 200, 2 stages: 300, 3 stages: 400" (student fares), check every ordered pair of stages: A→B 200, A→C 300, A→D 400, D→A 400, C→B 200, and so on. On a flat route, every pair costs the flat student fare.

**Acceptance Scenarios**:

1. **Given** a stage-based route, **When** a ride covers N stages in either direction, **Then** the student fare of the band for N stages is charged.
2. **Given** a ride longer than the highest band, **When** the fare is computed, **Then** the highest band's fare applies.
3. **Given** a flat route, **When** any ride is charged, **Then** the flat student fare applies and the destination stage is optional.
4. **Given** the student has reached their daily trip cap or their daily transit amount cap, **When** another fare is tapped, **Then** the ride is refused as "daily limit reached" and nothing changes. The terminal shows which cap was reached.
5. **Given** two terminals charge the same student at the same moment, **When** together they would break a cap or the balance, **Then** at most one succeeds.

---

### User Story 3 - Administrator sets up operators, vehicles, routes and fares (Priority: P2)

A platform administrator registers daladala operators (a SACCO or an individual owner), their vehicles by plate number, and their conductors. They create routes with a LATRA route code, an origin, a destination and the ordered stages in between, and set each route's fare rule. They assign a vehicle to a route and a conductor to a vehicle. They register a terminal for a vehicle and receive its secret once, and can revoke it.

**Why this priority**: A fare needs a route, a fare rule and a trusted terminal. For the demo these can be seeded, so this story comes second.

**Independent Test**: Create an operator, a vehicle, a route with three stages and a flat fare, and a terminal on the vehicle. Confirm the terminal shows the route and its stages. Revoke the terminal and confirm its next request is refused.

**Acceptance Scenarios**:

1. **Given** an operator, **When** the administrator creates a vehicle, a route with stages and a fare rule, and registers a terminal on the vehicle, **Then** the terminal shows the vehicle's plate, its route and the route's stages.
2. **Given** a plate number already registered, a route code already used, a stage list with fewer than two stages or duplicate stage names, a fare of 0 or a fraction, a student fare above the adult fare, or stage bands with gaps, **When** it is saved, **Then** it is rejected with a clear message.
3. **Given** a registered terminal, **When** the administrator views it again, **Then** the secret is not shown.
4. **Given** a route's fare rule is changed, **When** the next ride is charged, **Then** the new fare applies and past rides keep the fare they were charged.
5. **Given** a vehicle is moved to another route, **When** the terminal reloads, **Then** it shows the new route.

---

### User Story 4 - Guardian buys a weekly pass from the Transit pocket (Priority: P2)

A guardian, in the guardian portal, buys a weekly pass for their student. The pass price is taken from the Transit pocket. While the pass is valid, taps on covered rides are recorded as pass rides and cost nothing more.

**Why this priority**: A pass gives guardians a predictable weekly cost, but single fares already let students ride, so it comes after the fare itself.

**Independent Test**: Credit Transit with 10,000, buy a pass, and see Transit fall by the pass price. Tap a covered ride: it is recorded as a pass ride and Transit does not change. After the pass ends, the same tap is charged the normal fare.

**Acceptance Scenarios**:

1. **Given** Transit is at least the pass price, **When** the guardian buys a pass, **Then** Transit falls by the price through one ledger entry and the pass is valid for 7 days starting that day.
2. **Given** Transit is below the pass price, **When** the guardian buys a pass, **Then** it is refused and nothing changes.
3. **Given** a valid pass, **When** a covered ride is tapped, **Then** the ride is recorded at zero cost and the terminal shows "pass" with the pass end date.
4. **Given** a pass already covers the chosen week, **When** the guardian buys another, **Then** it is refused as "pass already active" if a pass for the same route overlaps.
5. **Given** a pass for route A, **When** the student rides on route B, **Then** the normal fare is charged. A pass covers one route only.

---

### User Story 5 - Administrator reviews and voids rides (Priority: P3)

An administrator lists rides (time, student, vehicle, route, stages, fare, status), newest first, filtered by operator, date and status. When a conductor charged by mistake, the administrator voids the ride: the fare goes back to the Transit pocket through a reversal and the ride is marked voided.

**Why this priority**: Mistakes will happen and the ledger is append-only, but the first tap demo does not need a correction path.

**Independent Test**: Charge a 300 fare, void it, and see Transit restored, the statement showing the fare and its reversal, and the ride marked voided. Void it again and get "already voided".

**Acceptance Scenarios**:

1. **Given** a fare of 300, **When** the administrator voids it with a reason, **Then** Transit is credited 300 by a reversal and the ride is marked voided, and it no longer counts towards the daily caps.
2. **Given** a voided ride, **When** it is voided again, **Then** it is refused and nothing changes.

### Edge Cases

- The same card is tapped twice within 2 minutes on the same vehicle (a nervous second tap). The second tap is refused as "already paid" and the terminal shows the earlier ride.
- A student boards with a card but the terminal is set to the wrong stage. The conductor can fix the stage before charging; after charging, the correction is a void by an administrator.
- A route's fare rule changes while a terminal has the old fares loaded. The ride is charged at the current server fare, and the terminal shows the charged amount.
- A vehicle has no route assigned. Its terminal shows that it cannot take fares until a route is assigned.
- The terminal loses the connection after sending a fare. The conductor retries; the repeated ride with the same reference is charged once.
- The terminal's clock is more than 5 minutes off. Its requests are refused and it tells the conductor to fix the device time.
- "Today" for caps and pass validity is the calendar day in Africa/Dar_es_Salaam.
- A student has a Meals balance but no Transit balance. The ride is refused; Meals funds are never used.
- A card belongs to a student of any school. Daladala fares are not tied to a school.

## Requirements *(mandatory)*

### Functional Requirements

**Network set-up**

- **FR-001**: Administrators MUST be able to create daladala operators (a name and whether it is a SACCO or an individual owner), vehicles with a unique plate number belonging to one operator, and conductors (name and phone) belonging to one operator.
- **FR-002**: Administrators MUST be able to create routes for an operator, with a LATRA route code that is unique within that operator, an origin, a destination, and an ordered list of at least two uniquely named stages from origin to destination.
- **FR-003**: Each route MUST have exactly one current fare rule: either flat (one adult fare and one student fare) or stage-based (bands by stages travelled, from 1 stage up to a maximum, without gaps, each with an adult and a student fare). All fares MUST be whole TZS above zero, and a student fare MUST NOT exceed the adult fare of the same band.
- **FR-004**: Administrators MUST be able to assign a vehicle to one route at a time, and one conductor to a vehicle at a time.
- **FR-005**: The system MUST NOT model DART/BRT or any bus rapid transit service. Only daladala operators, vehicles and routes exist.

**Terminals**

- **FR-006**: Administrators MUST be able to register a terminal for a vehicle and receive its secret exactly once, and to revoke it. Terminals MUST use the same signed-request protection as canteen terminals (signature, timestamp within 5 minutes, one-time value), and a revoked terminal's requests MUST be refused.
- **FR-007**: A terminal MUST only see and charge fares on its vehicle's current route.

**Fare engine and rides**

- **FR-008**: The fare MUST be computed on the server from the route's current fare rule, the boarding stage and the destination stage. Stages travelled is the distance between the two stages along the route, in either direction. A ride longer than the highest band MUST use the highest band. The student pays the student fare.
- **FR-009**: Before charging, the terminal MUST show the computed student fare and, after the tap, the student's first name, Transit balance, fare, pass status and remaining daily allowance only. It MUST NOT show the student's school, class, guardians or Meals balance.
- **FR-010**: A ride MUST be refused when the card is unknown, blocked or replaced; when a stage is not on the route or both stages are the same; or when the vehicle has no route.
- **FR-011**: A ride MUST be refused when the Transit pocket would go below zero. It MUST NOT use the Meals pocket.
- **FR-012**: The system MUST support optional per-student daily caps on the number of rides and on the total transit spend, set by a linked guardian. Posted (non-voided) rides of the current day count towards them, and a ride that would go over either cap MUST be refused as "daily limit reached". A pass ride costs nothing, so it counts towards the ride cap but not the spend cap.
- **FR-013**: A second tap of the same card on the same vehicle within 2 minutes MUST be refused as already paid.
- **FR-014**: All ride rules MUST be checked so that simultaneous rides for the same student cannot together break any rule.
- **FR-015**: An accepted ride MUST be recorded with its route, stages, fare charged, vehicle, operator, conductor (if assigned), terminal, student and card, and MUST charge the Transit pocket through exactly one balanced ledger entry of a new type, fare payment (student Transit pocket to operator payable).
- **FR-016**: Each ride MUST carry a reference generated by the terminal. Repeating it from the same terminal MUST return the original ride without charging again; the same reference with different contents MUST be rejected as a conflict.
- **FR-017**: Refusal reasons MUST be shown to the conductor in Swahili and English.

**Weekly pass**

- **FR-018**: A signed-in guardian MUST be able to buy a weekly pass for one route for a linked student, paid from the Transit pocket through one balanced ledger entry of a new type, pass purchase. A pass is valid for 7 calendar days starting on the day of purchase.
- **FR-019**: While a pass is valid, a ride on the pass's route MUST be recorded as a pass ride at zero cost, without a ledger entry, and still count towards the ride-count cap.
- **FR-020**: Administrators MUST be able to set or clear each route's weekly pass price in whole TZS above zero. A route without a price offers no pass. The pass purchase credits operator payable and records the route's operator.

**Guardian controls**

- **FR-021**: A signed-in guardian MUST be able to view and set or clear a linked student's daily ride cap and daily transit spend cap, view the student's passes and recent rides, and MUST get "not found" for students not linked to them.

**Review and correction**

- **FR-022**: Administrators MUST be able to list rides newest first, filtered by operator, date and status.
- **FR-023**: Administrators MUST be able to void a ride with a reason. Voiding MUST return the fare to the Transit pocket through a reversal entry, mark the ride voided, and happen at most once.

**Terminal app**

- **FR-024**: The conductor terminal MUST be installable on an Android device and run full-screen. It MUST require a connection in this phase and say clearly when it is offline.

### Key Entities

- **Operator**: a daladala SACCO or individual owner who receives fares. It has vehicles and conductors.
- **Vehicle**: a daladala identified by its plate number. It belongs to one operator and serves one route at a time.
- **Conductor**: a person who collects fares on a vehicle, with a name and a phone number.
- **Route**: an operator's LATRA-coded daladala route from an origin to a destination through ordered stages, with an optional weekly pass price.
- **Stage**: a named stop on a route, with its position in the order.
- **Fare rule**: a route's current fares, flat or by stages travelled, each with an adult and a student fare.
- **Terminal**: a registered conductor device bound to a vehicle (active or revoked), sharing the canteen terminals' signed-request protection.
- **Ride**: one fare tap. It has the route, stages, fare charged (zero for a pass ride), the terminal's reference, a status (posted or voided) and at most one ledger entry.
- **Weekly pass**: a 7-day pass for one route, bought for a student from the Transit pocket at the route's pass price.
- **Daily transit caps**: optional per-student ride-count and spend caps set by a guardian.
- **Ledger entry (existing)**: gains the types *fare payment* and *pass purchase*, which debit the student's Transit pocket and credit operator payable. A void uses the existing reversal.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: From the card tap to the "paid" screen takes under 3 seconds on the local network.
- **SC-002**: A conductor can charge a ride, including choosing the stages, in under 10 seconds.
- **SC-003**: The fare engine gives the expected student fare for 100% of ordered stage pairs on every test route.
- **SC-004**: Across repeated and concurrent sends of the same ride, each ride charges exactly once.
- **SC-005**: Under concurrent rides for one student, 0 cases break a cap or the Transit balance, and 0 rides take money from the Meals pocket.
- **SC-006**: 0 requests from revoked terminals, with bad signatures, or replayed, change any data.
- **SC-007**: The sum of all ledger balances remains 0 after any mix of fares, passes, voids, sales, top-ups and transfers.
- **SC-008**: The milestone demo works: a card tapped on the conductor terminal pays a daladala fare against the local system.

## Assumptions

- Only students pay with the card, so every ride is charged the student fare. Adult fares are stored to check the concession and for reporting.
- The student concession follows LATRA's published student fare for daladala routes. Administrators enter the actual values; the system does not fetch them.
- Peak and off-peak fares are not in this phase. Each route has one current fare rule.
- Student fares apply on any day and at any time; restricting the concession to school days or hours is out of scope.
- There is no conductor login. A registered terminal is trusted to charge for its vehicle until revoked, and admin pages stay unauthenticated for local use until roles arrive in Phase 7, as in earlier phases.
- Terminals are online-only in this phase. Offline rides, per-card offline limits and blocklists come in Phase 5. This is a recorded, temporary deviation from the offline-first principle, and the daladala terminal must not be used in real service until Phase 5 ships.
- Operator payable is one system account. Paying out to each operator comes with settlement in Phase 7; each ride and pass records its operator so the split can be made later.
- A weekly pass cannot be refunded or cancelled in this phase.
- A pass always starts on the day it is bought, and an overlapping pass on the same route is refused, so a guardian renews on the day after the old pass ends. Buying a future week in advance is out of scope.
- Transit remains daladala-only (Principle I).
