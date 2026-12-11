# Feature Specification: Offline Terminals and Sync

**Feature Branch**: `005-offline-sync`

**Created**: 2026-12-11

**Status**: Draft

**Input**: User description: "005-offline-sync: Offline-first canteen and daladala terminals with an offline queue and idempotent sync. Terminals (canteen POS and daladala conductor, PWA with Web NFC) must keep accepting card taps without connectivity. Each tap is queued locally (IndexedDB) with a client-generated UUID and a per-device sequence number, decided offline against a cached server-issued snapshot (per-card offline spend limits per pocket, blocklist of lost/blocked cards, canteen menu/meal rules or route fares, daily caps, weekly passes, guardian limits/allergens), then synced in batches when connectivity returns. Sync is idempotent (exactly-once posting) using the existing sale/ride UUID idempotency keys, ordered by device sequence, returns per-item results (posted, duplicate, rejected with reason), and detects sequence gaps. Offline posts may take a pocket below zero only up to the server-issued per-card offline limit (online posts never go negative); negative balances are visible to admins and guardians and are cleared first by top-ups. Admins see per-device sync status: last sync, queued/lagging items, sequence gaps, and rejected offline transactions. No DART/BRT."

## Clarifications

### Session 2026-12-11

- Q: When an offline tap syncs and the server finds it breaks a rule the terminal could not see (card blocked after the last refresh, two offline terminals together going past the offline limit, a cap reached on another terminal), what happens? The student has already eaten or ridden. → A: It is posted, because the ledger must record what really happened, and it is flagged as an exception for administrator review. The pocket may go further below zero; the next top-up clears the debt.
- Q: How is the per-card offline limit set? → A: A system default per pocket set by administrators, which administrators can override per card. A limit of 0 means an offline tap may spend only the balance the terminal last knew.
- Q: How long may a terminal keep taking taps offline after its last refresh? → A: 24 hours. After that it refuses taps until it reconnects.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Cashier and conductor keep charging when the connection drops (Priority: P1)

The canteen has no signal at lunch, or the daladala drives through an area without coverage. The terminal keeps working: the student taps, the terminal checks the card against what it last downloaded from the server (balance, blocked cards, the student's limits and passes), shows the usual result with an "offline" mark, and keeps the sale or ride in a local queue. Nothing is lost if the app is closed or the phone restarts. When the connection comes back, the terminal sends the queue on its own, and each sale or ride is charged exactly once.

**Why this priority**: This is the phase. The offline-first principle says terminals must not stop when the network does; 003 and 004 terminals were accepted as online-only until this phase ships.

**Independent Test**: With a refreshed terminal, cut the network. Charge three meals (or rides). Each shows "paid (offline)" and the queue count is 3. Close and reopen the app: the queue is still 3. Restore the network: the queue drains to 0, the student's pocket falls by the three amounts, and the statement shows three purchases, each once. Send the same queue again: nothing changes.

**Acceptance Scenarios**:

1. **Given** a terminal refreshed less than 24 hours ago and no connection, **When** a card with enough last-known balance is tapped for an allowed sale or ride, **Then** the terminal shows "paid" marked offline with the expected new balance and adds the tap to its queue.
2. **Given** queued taps, **When** the app is closed, the device restarts, or the page reloads, **Then** the queue and its numbering are kept.
3. **Given** queued taps and the connection returns, **When** the terminal syncs, **Then** every queued tap is charged exactly once in the order it was taken, the queue empties, and each tap's outcome is kept on the terminal until it is confirmed.
4. **Given** a sync whose answer is lost, **When** the terminal sends the same taps again, **Then** they are reported as already recorded and nothing is charged again.
5. **Given** a tap that was sent online but whose answer never arrived, **When** the terminal gives up waiting, **Then** the tap goes into the queue with the same reference and is charged at most once.
6. **Given** a connection that comes and goes, **When** the terminal is online, **Then** new taps are charged online as before and queued taps are sent before or alongside them without double charging.

---

### User Story 2 - Offline taps stay within safe limits (Priority: P1)

Offline, the terminal cannot ask the server, so it decides with the data it last downloaded. It refuses taps for blocked or unknown cards and applies the same rules as online: Meals or Transit only, allergen-restricted items, one meal per session, daily limits and caps, weekly passes, the double-tap guard. It counts the taps it has queued itself, so a student cannot spend the same balance twice at one terminal. An offline tap may take the pocket below zero, but only down to the card's offline limit. After 24 hours without a refresh the terminal stops taking taps.

**Why this priority**: Offline acceptance without limits is an open cheque. The limits are what make offline mode safe enough to use.

**Independent Test**: Set the Meals offline limit to 1,000. With Meals = 500 last known, go offline and charge 1,500: accepted (500 − 1,500 = −1,000). Charge another 100: refused, "offline limit reached". Tap a card that was blocked before the refresh: refused. Leave the terminal unrefreshed past 24 hours: every tap is refused with "connect to refresh".

**Acceptance Scenarios**:

1. **Given** last-known balance B, queued spending Q at this terminal for the same pocket, and offline limit L, **When** a tap of amount A is made offline, **Then** it is accepted only if B − Q − A ≥ −L, and otherwise refused as "offline limit reached".
2. **Given** a card that was blocked, lost or replaced at the last refresh, or a card the terminal does not know, **When** it is tapped offline, **Then** it is refused and nothing is queued.
3. **Given** the student's guardian has restricted an item, **When** the cashier adds it offline, **Then** the sale is refused as "item not allowed for this student", and the terminal holds no allergy information, only which items are not allowed.
4. **Given** a meal already taken this session (online before the refresh or queued offline at this terminal), a daily limit or cap reached, or a second tap on the same vehicle within 2 minutes, **When** the tap is made offline, **Then** it is refused with the same reason as online.
5. **Given** a valid weekly pass for the vehicle's route in the downloaded data, **When** the student taps offline, **Then** a pass ride is recorded at zero cost.
6. **Given** the last refresh was more than 24 hours ago, **When** a card is tapped, **Then** it is refused with "connect to refresh" until the terminal refreshes.
7. **Given** a terminal that is online, **When** some time passes, **Then** it refreshes its offline data at least every 5 minutes and after every sync, and shows when it last did.

---

### User Story 3 - The server posts synced taps truthfully and flags breaches (Priority: P1)

When queued taps arrive, the server posts them as of the time they were taken. A tap that would break a rule the terminal could not have known about (the card was blocked after the refresh, two offline terminals together spent past the offline limit, a cap was reached on another terminal) is still posted, because the meal was eaten or the ride taken, and it is flagged as an exception with its reasons. Only taps the server cannot record at all are rejected: a card the system has never issued, an item or route that does not exist, or a reference reused with different contents.

**Why this priority**: The ledger must match reality. Rejecting a served meal would hide a debt; posting it silently would hide a risk.

**Independent Test**: Take two terminals offline. On each, charge the same student 1,000 from Meals = 1,500 with offline limit 0. Sync both: both post, Meals = −500, and the second sale appears as an exception "offline limit exceeded". Block a card online, then sync an offline tap of it taken before the terminal refreshed: it posts and is flagged "card blocked".

**Acceptance Scenarios**:

1. **Given** a synced tap that the server's rules accept, **When** it is posted, **Then** it is recorded exactly like an online sale or ride, marked as taken offline, with its tap time, device sequence number and sync time.
2. **Given** a synced tap that breaks a balance, limit, cap, session, allergen, card-status or double-tap rule at the server, **When** it is posted, **Then** it is posted and recorded as an exception listing every broken rule.
3. **Given** a synced tap with an unknown card, an unknown item or route, invalid contents, or a reference already used with different contents, **When** it arrives, **Then** it is rejected with a reason, nothing is charged, and the terminal and the administrator see it.
4. **Given** a sync, **When** the server answers, **Then** it gives one result per tap: posted, posted with exception, already recorded, or rejected with reason.
5. **Given** "today" for caps, limits and meal sessions, **When** an offline tap is checked, **Then** the day and session of the tap's own time (Africa/Dar_es_Salaam) are used, not the sync time.
6. **Given** a tap time more than 5 minutes after the sync time, or outside the 24-hour window of the offline data it was decided with, **When** it arrives, **Then** it is posted with the sync time as its time and flagged "clock suspicious".
7. **Given** a revoked terminal, or a sync whose signature does not verify, **When** it arrives, **Then** the whole sync is refused and nothing is charged.

---

### User Story 4 - Negative balances are visible and repaid first (Priority: P2)

Offline taps can leave a pocket below zero. Guardians see the negative balance as an amount owed on their student's page; administrators see it on the student page and in a list of students with negative balances. The next top-up into that pocket clears the debt first, and online taps and pocket transfers are refused until the pocket is back to zero or above.

**Why this priority**: A debt nobody sees is not repaid. This comes after the sync itself, because it only matters once offline taps post.

**Independent Test**: Bring Meals to −700 through an offline sale. The guardian page shows "Meals: −700 (owed)". An online tap is refused for insufficient funds. Top up 2,000: Meals = 1,300.

**Acceptance Scenarios**:

1. **Given** a pocket below zero, **When** a guardian or administrator views the student, **Then** the balance is shown as negative and labelled as owed.
2. **Given** a pocket below zero, **When** an online tap or a pocket transfer from it is attempted, **Then** it is refused for insufficient funds.
3. **Given** a pocket of −700, **When** 2,000 is topped up into it, **Then** the balance is 1,300.
4. **Given** online activity, **When** it is posted, **Then** no online sale, ride, pass purchase or transfer ever takes a pocket below zero.

---

### User Story 5 - Administrator sets offline limits and watches terminal sync (Priority: P2)

An administrator sets the default offline limit for Meals and for Transit, and can override it for one card (for example 0 for a student who has run up debt). On a terminals sync page they see every terminal with the time of its last refresh and last sync, the taps it reported waiting, gaps in its sequence numbers (taps the server never received), and its rejected taps. An exceptions list shows posted taps that broke a rule, which the administrator can mark as reviewed with a note, and can void like any other sale or ride.

**Why this priority**: The defaults let offline mode work from the start (seeded), so management and monitoring come second.

**Independent Test**: Set the Meals default to 2,000 and one card's override to 0. Refresh a terminal: that card cannot go below its last-known balance offline, other cards can go to −2,000. Sync a queue with sequence numbers 1, 2 and 4: the sync page shows a gap at 3.

**Acceptance Scenarios**:

1. **Given** an administrator, **When** they set a default offline limit per pocket or a per-card override in whole TZS of 0 or more, or clear the override, **Then** terminals receive the new value at their next refresh.
2. **Given** terminals that have synced, **When** the administrator opens the sync page, **Then** each terminal shows its last refresh, last sync, the queue length it last reported, its highest sequence number received, any missing sequence numbers, and its count of rejected taps and open exceptions.
3. **Given** a terminal that has not synced for more than 24 hours while it reported waiting taps, **When** the administrator views the sync page, **Then** it is highlighted as lagging.
4. **Given** an exception, **When** the administrator marks it reviewed with a note, **Then** it leaves the open list and keeps the note; voiding it uses the existing void.

### Edge Cases

- A card is replaced while a terminal is offline. The old card stays usable at that terminal until its next refresh (bounded by the offline limit and the 24-hour window); its synced taps post to the student and are flagged "card blocked or replaced".
- The same student taps at two offline terminals. Each terminal only knows its own queue; the server posts both and flags any rule broken together.
- A new student or a new card is issued after the terminal's last refresh. Offline, the card is unknown to the terminal and is refused.
- A top-up arrives while the terminal is offline. The terminal still uses the older balance until it refreshes, which is safe (more refusals, never more spending).
- An admin voids a sale while the terminal holds its own copy. The terminal's local record is just history; the server is the authority.
- The device's storage is wiped with taps still queued. Those taps are lost; the server sees the gap in sequence numbers and the sync page shows it. The terminal's sequence numbering continues from the server's last known number after re-registration or refresh, so numbers are never reused.
- A device is revoked while it holds queued taps. Its sync is refused; the administrator sees the lost queue through the reported queue length and gaps. Re-registering gives a new terminal.
- A menu price or route fare changes while a terminal is offline. The offline tap is charged at the price the terminal showed (the price in force at the last refresh), and the server records that price.
- A sync batch is too large for one request. The terminal sends it in batches of at most 100 taps, in sequence order.
- The double-tap guard (2 minutes on the same vehicle) is applied offline against the terminal's own taps and recent rides in the downloaded data.
- A tap is refused offline. Nothing is queued and nothing is charged; refusals are not synced.

## Requirements *(mandatory)*

### Functional Requirements

**Offline data on the terminal**

- **FR-001**: A registered, active terminal MUST be able to download its offline data: for each card it may accept, the card's status, the student's first name (and class for canteen terminals), the relevant pocket balance, the effective offline limit, today's remaining daily limits or caps, today's meal sessions already used (canteen), passes for the vehicle's route (daladala), the most recent ride time on the vehicle (daladala), and the items not allowed for that student (canteen); plus its menu and sessions or its route, stages and fares, and the time the data was issued.
- **FR-002**: The offline data MUST NOT contain allergen information, guardian details, the other pocket's balance, or students the terminal may not serve. A canteen terminal MUST receive only cards of its school's students; a daladala terminal receives all issued cards.
- **FR-003**: Blocked, lost and replaced cards MUST appear in the offline data as not allowed, so the terminal refuses them offline.
- **FR-004**: The terminal MUST refresh its offline data at least every 5 minutes while online and after every sync, and show the time of the last refresh.
- **FR-005**: The terminal MUST refuse all taps when its last successful refresh is more than 24 hours old, telling the operator to connect.

**Offline decisions**

- **FR-006**: When it cannot reach the server, or a request's outcome is unknown, the terminal MUST decide the tap with its offline data and apply every rule it applies online: card status, pocket separation, items not allowed, one meal per session, meal items only inside sessions, daily limits and caps, passes, and the double-tap guard, counting its own queued taps.
- **FR-007**: The terminal MUST accept an offline tap only if the last-known balance, minus this terminal's queued spending from that pocket since the refresh, minus the amount, is at least the negative of the card's offline limit. Otherwise it MUST refuse it as "offline limit reached".
- **FR-008**: An offline result MUST be shown to the operator marked as offline, with the expected new balance, in Swahili and English.

**Queue**

- **FR-009**: Each accepted offline tap MUST be stored on the device with its terminal-generated reference, a per-terminal sequence number that increases by one with each queued tap and is never reused, the tap time, the issue time of the offline data it was decided with, and the full sale or ride contents including the price shown.
- **FR-010**: The queue MUST survive app closure, page reload and device restart, and taps MUST leave it only when the server has confirmed them as posted, already recorded or rejected.
- **FR-011**: The terminal MUST show how many taps are waiting and the result of the last sync.

**Sync**

- **FR-012**: The terminal MUST send queued taps automatically when the connection returns, in sequence order, in signed batches of at most 100, and MUST let the operator start a sync by hand.
- **FR-013**: Sync MUST be idempotent: a tap whose reference was already recorded from this terminal (online or by an earlier sync) MUST be answered "already recorded" without charging again; a reused reference with different contents MUST be rejected as a conflict.
- **FR-014**: The server MUST answer each tap with one of: posted, posted with exception (with the broken rules), already recorded, or rejected (with the reason).
- **FR-015**: The server MUST post a synced tap as of its tap time, using that time's day and meal session (Africa/Dar_es_Salaam) for limits, caps and sessions, and the price the terminal charged.
- **FR-016**: A synced tap MUST be rejected only when it cannot be recorded: unknown card, unknown or other canteen's item, unknown or other route's stage, invalid amounts or contents, or a reference conflict.
- **FR-017**: A synced tap that breaks any other rule at the server (insufficient funds beyond the offline limit, card blocked or replaced, card of another school, item not allowed, meal session rule, daily limit or cap, double tap, clock suspicious) MUST still be posted and MUST be recorded as an exception listing every broken rule.
- **FR-018**: A tap time more than 5 minutes after the sync time, more than 5 minutes before the issue time of the offline data it was decided with, or more than 24 hours after that issue time, MUST be replaced by the sync time and flagged "clock suspicious".
- **FR-019**: Sync requests MUST use the existing terminal signature protection; a revoked terminal's sync MUST be refused entirely.
- **FR-020**: The server MUST record, per terminal, the sequence numbers received, the highest one, the missing ones below it, the last sync time, the last refresh time and the queue length the terminal last reported.
- **FR-021**: Each recorded sale or ride MUST show whether it was taken online or offline and, if offline, its tap time, sequence number and sync time.

**Balances**

- **FR-022**: Online sales, rides, pass purchases and pocket transfers MUST NOT take a pocket below zero, and MUST be refused while the pocket is below zero.
- **FR-023**: Only synced offline taps MAY take a pocket below zero. Top-ups and other credits apply to the balance as usual, so they clear any negative balance first.
- **FR-024**: Guardians and administrators MUST see a negative pocket balance shown as an amount owed. Administrators MUST be able to list students with a negative balance.

**Administration**

- **FR-025**: Administrators MUST be able to set the default offline limit for Meals and for Transit, and to set or clear a per-card override, in whole TZS of 0 or more.
- **FR-026**: Administrators MUST be able to see, per terminal, the sync status in FR-020, with terminals highlighted as lagging when they reported waiting taps and have not synced for more than 24 hours.
- **FR-027**: Administrators MUST be able to list rejected taps and exceptions, filtered by terminal, date and open/reviewed, and mark an exception reviewed with a note. Exceptions are voided with the existing void.
- **FR-028**: The system MUST NOT model DART/BRT or any bus rapid transit service.

### Key Entities

- **Offline data snapshot**: what a terminal downloads to decide taps offline: per-card status, balance, limits, passes and disallowed items for the cards it may serve, plus its menu or route fares, with the time it was issued.
- **Offline limit**: how far below zero an offline tap may take a pocket. A system default per pocket, with an optional per-card override.
- **Queued tap**: a sale or ride accepted offline and kept on the device, with its reference, sequence number, tap time and contents.
- **Terminal sync state**: per terminal, the last refresh, last sync, reported queue length, highest sequence number received and missing numbers.
- **Sync rejection**: a synced tap that could not be recorded, with its reason and contents, kept for the administrator.
- **Exception**: a posted offline tap that broke one or more rules at the server, with the rules broken, and a review status and note.
- **Sale and ride (existing)**: gain whether they were taken offline, the tap time, sequence number and sync time.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: With no connection, a cashier or conductor completes a tap to "paid (offline)" in under 2 seconds.
- **SC-002**: 100% of queued taps survive app closure and device restart and are posted exactly once after the connection returns.
- **SC-003**: Across repeated, partial and concurrent syncs of the same queue, each tap is charged exactly once.
- **SC-004**: A queue of 500 taps is fully synced within 1 minute of the connection returning on the local network.
- **SC-005**: At a single terminal, no pocket ever goes below the negative of its offline limit through offline taps.
- **SC-006**: 0 online transactions take a pocket below zero.
- **SC-007**: Every synced tap that broke a rule appears as an exception, and every missing sequence number appears on the sync page.
- **SC-008**: The sum of all ledger balances remains 0 after any mix of online and offline sales, rides, passes, voids, top-ups and transfers.
- **SC-009**: The milestone demo works: both terminals take taps with the network off and post them all exactly once when it comes back.

## Assumptions

- The terminals stay installable web apps; the queue and offline data are kept in the browser's durable storage on the device. A terminal is used by one operator at a time.
- Offline taps of one terminal are trusted to the extent of the offline limit; the risk across several terminals is accepted and surfaced as exceptions, per the clarification.
- Default offline limits are seeded as Meals 2,000 TZS and Transit 1,000 TZS and can be changed by administrators.
- The snapshot for a daladala terminal covers all issued cards; at this pilot's scale (thousands of cards) this fits on a phone. Narrowing it is future work.
- A card unknown to the terminal is refused offline; there is no "accept unknown cards" mode.
- A stolen device is handled by revoking it; data already downloaded to it holds first names, classes, balances and limits for its school or all cards and is accepted at pilot scale. The 24-hour window limits how stale it can be.
- Tap times come from the device clock. Requests are already refused when the device clock is more than 5 minutes off while online; offline drift is caught by the "clock suspicious" rule.
- Collection of debt beyond top-ups (reminders, blocking the card automatically) is out of scope; administrators can set a card's offline limit to 0. Notifying guardians of a negative balance comes with SMS in Phase 6.
- Admin pages stay unauthenticated for local use until roles arrive in Phase 7, as in earlier phases.
- Transit remains daladala-only (Principle I).
