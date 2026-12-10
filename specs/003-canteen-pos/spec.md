# Feature Specification: Canteen Point of Sale

**Feature Branch**: `003-canteen-pos`

**Created**: 2026-12-10

**Status**: Draft

**Input**: User description: "003-canteen-pos: Canteen point-of-sale for school meals (Kadi Moja phase 3). A school canteen (merchant) has meal sessions (e.g. BREAKFAST, LUNCH with local start/end times) and menu items (price in whole TZS, is_meal flag, allergen tags from a fixed list: PEANUT, TREE_NUT, MILK, EGG, FISH, SHELLFISH, WHEAT, SOY, SESAME). Admins register canteen terminal devices; each device gets a one-time secret and signs every request with HMAC (timestamp + nonce, replay-protected); devices can be revoked. No cashier login in this phase (RBAC is phase 7). An installable Next.js PWA at /terminal/canteen reads the student's NFC card UID via Web NFC (with a simulate-tap input on desktop), shows a lookup preview (first name, class, meals balance, remaining daily limit — never allergy data), and charges the student's MEALS pocket for the selected items. Rules enforced server-side under a lock: card must be ACTIVE and belong to a student of the canteen's school; no item may carry an allergen the student's guardian has marked (refused as 'item not allowed for this student', without revealing the allergy); at most one meal item per student per meal session per day, meal items refused outside sessions while snacks are allowed; daily canteen spend limit = the lowest of an optional school default and an optional guardian-set per-student limit; pocket may not go negative. Each sale is one MEAL_PURCHASE ledger entry (STUDENT_MEALS → MERCHANT_PAYABLE), idempotent by a terminal-generated client sale id. Admins list sales and can void a sale (ledger reversal). Guardians set their students' allergens and daily meal limit in the guardian portal. Online-only in this phase (offline queue is phase 5). Daladala only for transit. Milestone: tap to pay a meal on an Android phone/POS against the local backend."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Cashier charges a meal with a card tap (Priority: P1)

At the canteen counter, the cashier picks the items a student wants on the canteen terminal (an Android phone or POS device). The student taps their card or wristband. The terminal shows the student's first name, class, Meals balance and how much they can still spend today, and the cashier confirms. The student's Meals pocket is charged for the total and the terminal shows a clear "paid" result with the new balance. If the sale cannot go through, the terminal says why in Swahili or English, and nothing is charged.

**Why this priority**: This is the milestone of the phase: money that guardians topped up in Phase 2 is spent on food. Everything else in this phase supports it.

**Independent Test**: Seed a canteen with a menu and a registered terminal, and credit a student's Meals pocket with 5,000 TZS. Tap the student's card for a 1,500 TZS lunch: Meals becomes 3,500, and the statement shows one meal purchase of 1,500.

**Acceptance Scenarios**:

1. **Given** a student with Meals = 5,000 and an active card, **When** the cashier charges a 1,500 TZS lunch during the lunch session, **Then** Meals = 3,500, the statement shows one meal purchase of 1,500, and the terminal shows "paid" with the new balance.
2. **Given** Meals = 1,000, **When** the cashier charges 1,500, **Then** the sale is refused for insufficient funds and nothing changes.
3. **Given** a blocked or replaced card, or a card the system does not know, **When** it is tapped, **Then** the sale is refused with the reason (card blocked, card not recognised) and nothing changes.
4. **Given** a card of a student from a different school, **When** it is tapped at this canteen, **Then** the sale is refused and nothing changes.
5. **Given** the terminal sends the same sale twice (a retry after a network drop), **When** both arrive, **Then** the student is charged once and both answers show the same sale.
6. **Given** a terminal that has been revoked, or a request whose signature does not verify, is too old, or repeats an earlier request, **When** it arrives, **Then** it is refused and nothing changes.
7. **Given** a desktop browser without card-reading support, **When** the cashier types a card number into the "simulate tap" field, **Then** the sale works the same way as a real tap.

---

### User Story 2 - The school's meal rules are enforced at the counter (Priority: P1)

Each student gets at most one meal per meal session per day (for example one breakfast and one lunch). Meals can only be sold during a meal session, while snacks and drinks can be sold at any time. A student cannot spend more in the canteen per day than their daily limit. A student is never sold an item containing an allergen their guardian has marked, and the cashier is told only that the item is not allowed for this student.

**Why this priority**: Guardians fund the card on the promise that the money buys the child proper meals and that the child is safe. Without these rules the card is just a wallet.

**Independent Test**: With a school default limit of 3,000 TZS and a guardian limit of 2,000 TZS, sell a 1,500 lunch, then try a second lunch (refused, meal already taken), then a 600 snack (refused, over the limit), then a 400 snack (allowed). Mark PEANUT for the student and try a peanut item (refused, item not allowed).

**Acceptance Scenarios**:

1. **Given** a student already bought a meal item during today's lunch session, **When** another meal item is charged in the same session, **Then** it is refused as "meal already taken" and nothing changes.
2. **Given** the time is outside every meal session, **When** a meal item is charged, **Then** it is refused as "no meal session now", but snack-only sales still go through.
3. **Given** a school default daily limit of 3,000 and a guardian limit of 2,000 for this student, **When** the student's purchases today would total more than 2,000, **Then** the sale is refused as "daily limit reached" and nothing changes.
4. **Given** only a school default limit is set, or only a guardian limit, **When** sales are made, **Then** the one that is set applies; **given** neither is set, **Then** no daily limit applies.
5. **Given** the guardian marked MILK for the student, **When** an item tagged MILK is in the sale, **Then** the whole sale is refused as "item not allowed for this student", and the terminal never names the allergy.
6. **Given** a voided sale earlier today, **When** limits and the one-meal rule are checked, **Then** the voided sale does not count.
7. **Given** two terminals charge the same student at the same moment, **When** together they would break the daily limit, the one-meal rule or the balance, **Then** at most one succeeds.

---

### User Story 3 - Administrator sets up the canteen and registers terminals (Priority: P2)

A school administrator creates the school's canteen, its meal sessions (code, start and end time), and its menu items (name, price, whether it is a meal, allergen tags). They can deactivate an item instead of deleting it. They set the school's default daily meal limit. They register a terminal for the canteen and receive its secret once, to enter on the device. They can revoke a lost terminal, after which it can no longer charge.

**Why this priority**: A sale needs a menu and a trusted terminal. For the demo these can be seeded, so this story is second in priority.

**Independent Test**: Create a canteen, a lunch session from 12:00 to 14:00, and two items. Register a terminal and confirm the terminal's menu shows both items. Revoke it and confirm its next request is refused.

**Acceptance Scenarios**:

1. **Given** a school, **When** the administrator creates a canteen with sessions and items, **Then** a registered terminal of that canteen shows the active items and the current session.
2. **Given** a registered terminal, **When** the administrator views it again, **Then** the secret is not shown; it was shown only once, at registration.
3. **Given** a revoked terminal, **When** it sends any request, **Then** the request is refused.
4. **Given** an item with a price of 0, a negative price, a fraction of a shilling, an unknown allergen tag, or overlapping meal sessions, **When** it is saved, **Then** it is rejected with a clear message.
5. **Given** an item is deactivated, **When** the terminal loads the menu, **Then** the item is no longer offered and cannot be sold, and past sales still show it.

---

### User Story 4 - Guardian sets allergens and a daily meal limit (Priority: P2)

In the guardian portal, a guardian opens their student's page and ticks the allergens that apply from the fixed list. They can set a daily canteen limit for the student, or clear it. The page shows the school's default limit, if any, and explains that the lower of the two applies.

**Why this priority**: The allergen and limit rules in Story 2 need a source. Guardians are the right owners of this information about their child.

**Independent Test**: As a guardian, mark PEANUT and set a limit of 2,000. Confirm that a peanut item and a sale over 2,000 are refused at the terminal. As a different guardian, try to change the first student's settings and get "not found".

**Acceptance Scenarios**:

1. **Given** a signed-in guardian, **When** they save allergens and a daily limit for a linked student, **Then** the next sale at the canteen follows them.
2. **Given** a guardian not linked to a student, **When** they try to read or change that student's allergens or limit, **Then** the system answers as if the student does not exist.
3. **Given** a limit of 0, a negative number or a fraction, **When** it is saved, **Then** it is rejected. Clearing the limit removes the guardian's limit.

---

### User Story 5 - Administrator reviews and voids canteen sales (Priority: P3)

A school administrator lists canteen sales (time, student, terminal, items, total, status), newest first, and can filter by date. If the cashier charged by mistake, the administrator voids the sale: the money returns to the student's Meals pocket through a reversal, and the sale is marked voided.

**Why this priority**: Mistakes at the counter will happen, and the ledger is append-only, so a correction path is needed. It is not needed for the first tap-to-pay demo.

**Independent Test**: Make a 1,500 sale, void it, and see Meals back at the original balance, the statement showing the purchase and its reversal, and the sale marked voided. Void it again and get "already voided".

**Acceptance Scenarios**:

1. **Given** a sale of 1,500, **When** the administrator voids it with a reason, **Then** the student's Meals pocket is credited 1,500 by a reversal entry and the sale is marked voided.
2. **Given** a voided sale, **When** it is voided again, **Then** it is refused and nothing changes.

### Edge Cases

- The card is tapped before any item is chosen. The terminal shows the lookup preview only; nothing is charged until the cashier confirms a non-empty sale.
- The same item is chosen several times (two juices). Quantities are allowed; a quantity above 1 of a meal item is refused by the one-meal rule.
- A menu item's price changes after the cashier loaded the menu. The sale is charged at the current server price, and the terminal shows the charged total. A deactivated item in the cart makes the sale fail with "item no longer available".
- A meal session spans the time the sale is made at its exact start or end minute. The start is inclusive and the end exclusive.
- The terminal loses the connection after sending a sale. The cashier retries; the repeated sale with the same sale reference is charged once.
- The terminal's clock is wrong by more than a few minutes. Its requests are refused as too old, and the terminal tells the cashier to fix the device time.
- A guardian lowers the daily limit below what the student already spent today. Past sales stand; further sales are refused until the next day.
- A student has two linked guardians who set different limits. The last saved guardian limit is the student's limit (one limit per student).
- "Today" for limits and sessions is the calendar day in Africa/Dar_es_Salaam.
- A student's card is replaced. The new card works at once; the old one is refused.
- The browser does not support card reading, or the page is not served securely. The terminal explains that card reading is unavailable and offers the simulate-tap field.

## Requirements *(mandatory)*

### Functional Requirements

**Canteen set-up**

- **FR-001**: Administrators MUST be able to create a canteen for a school, and to create, edit and deactivate its menu items with a name, a whole-TZS price above zero, a meal or snack flag, and zero or more allergen tags from the fixed list PEANUT, TREE_NUT, MILK, EGG, FISH, SHELLFISH, WHEAT, SOY, SESAME.
- **FR-002**: Administrators MUST be able to define a canteen's meal sessions, each with a code (such as BREAKFAST or LUNCH) and a local start and end time. Sessions of one canteen MUST NOT overlap.
- **FR-003**: Administrators MUST be able to set or clear a school's default daily meal limit in whole TZS.

**Terminals**

- **FR-004**: Administrators MUST be able to register a terminal for a canteen and receive its secret exactly once. The system MUST NOT be able to show the secret again later.
- **FR-005**: Administrators MUST be able to revoke a terminal. A revoked terminal's requests MUST be refused.
- **FR-006**: Every terminal request MUST be signed with the terminal's secret and carry a timestamp and a one-time value. Requests with a wrong signature, a timestamp more than 5 minutes from server time, or a repeated one-time value MUST be refused before anything else happens.
- **FR-007**: A terminal MUST only see and sell its own canteen's menu.

**Sales**

- **FR-008**: The terminal MUST read the card identifier by tapping the card on a device that supports it, and MUST offer a manual "simulate tap" entry for devices that do not.
- **FR-009**: After a tap, the terminal MUST show the student's first name, class, Meals balance and remaining daily allowance. It MUST NOT show allergy information or any other personal data.
- **FR-010**: A sale MUST be refused when the card is unknown, blocked or replaced, or when it belongs to a student of a different school than the canteen.
- **FR-011**: A sale MUST be refused, as a whole, when any item carries an allergen marked for the student. The refusal MUST say only that an item is not allowed for this student.
- **FR-012**: A sale MUST be refused when it would give the student more than one meal item in the current meal session on the current day, or when it contains a meal item outside every meal session. Snack-only sales MUST be allowed at any time.
- **FR-013**: A sale MUST be refused when the student's posted (non-voided) canteen purchases today plus this sale would exceed the student's effective daily limit: the lower of the school default and the guardian limit, whichever are set. With neither set, no daily limit applies.
- **FR-014**: A sale MUST be refused when the Meals pocket would go below zero. It MUST NOT use the Transit pocket.
- **FR-015**: All sale rules MUST be checked so that simultaneous sales for the same student cannot together break any rule.
- **FR-016**: An accepted sale MUST be recorded with its items, quantities and prices at the time of sale, the terminal, the canteen, the student, the card and the meal session, and MUST charge the Meals pocket through exactly one balanced ledger entry of a new type, meal purchase (student Meals pocket to merchant payable).
- **FR-017**: Each sale MUST carry a reference generated by the terminal. Repeating a sale with the same terminal and reference MUST return the original sale without charging again; the same reference with different contents MUST be rejected as a conflict.
- **FR-018**: Refusal reasons MUST be shown to the cashier in Swahili and English.

**Guardian controls**

- **FR-019**: A signed-in guardian MUST be able to view and set the allergens of a linked student from the fixed list.
- **FR-020**: A signed-in guardian MUST be able to set or clear a linked student's daily meal limit in whole TZS above zero, and MUST see the school default.
- **FR-021**: Guardians MUST NOT be able to read or change these settings for students not linked to them; such students MUST be answered as not found.

**Review and correction**

- **FR-022**: Administrators MUST be able to list canteen sales newest first, filtered by date, with items, total, terminal, student and status.
- **FR-023**: Administrators MUST be able to void a sale with a reason. Voiding MUST return the money to the Meals pocket through a reversal entry, mark the sale voided, and happen at most once.

**Terminal app**

- **FR-024**: The terminal MUST be installable on an Android device's home screen and run full-screen.
- **FR-025**: The terminal MUST require a working connection in this phase, and MUST tell the cashier clearly when it is offline instead of appearing to charge.

### Key Entities

- **Canteen**: the school's food merchant. It belongs to one school and has meal sessions, menu items and terminals.
- **Meal session**: a named daily time window (such as breakfast or lunch) during which a student may buy one meal.
- **Menu item**: something the canteen sells, with a price, a meal or snack flag, allergen tags and an active flag.
- **Student allergen**: an allergen from the fixed list that a guardian has marked for a student.
- **Daily meal limit**: an optional default on the school and an optional guardian value on the student. The lower one applies.
- **Terminal**: a registered canteen device with a status (active or revoked). It has a secret that is shown once.
- **Sale**: one charge at the counter. It has its items with prices at sale time, a total, the terminal's reference, the meal session, a status (posted or voided) and exactly one ledger entry.
- **Ledger entry (existing)**: gains a new type, *meal purchase*, which debits the student's Meals pocket and credits merchant payable. A void uses the existing reversal.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: From the card tap to the "paid" screen takes under 3 seconds on the local network.
- **SC-002**: A cashier can complete a typical one-meal sale in under 15 seconds, including picking the item.
- **SC-003**: Across repeated and concurrent sends of the same sale, each sale charges exactly once.
- **SC-004**: Under concurrent sales for one student, 0 cases break the daily limit, the one-meal rule or the balance.
- **SC-005**: 0 sales containing an item with a marked allergen are accepted, and 0 terminal screens or responses reveal a student's allergens.
- **SC-006**: 0 requests from revoked terminals, with bad signatures, or replayed, change any data.
- **SC-007**: The sum of all ledger balances remains 0 after any mix of sales, voids, top-ups and transfers.
- **SC-008**: The milestone demo works: a real card tapped on an Android phone or POS pays for a meal against the local system.

## Assumptions

- Each school has one canteen in this phase. The data allows more than one per school later.
- There is no cashier login. A registered terminal is trusted to sell for its canteen until revoked. Staff accounts and roles arrive in Phase 7, and admin pages stay unauthenticated for local use until then, as in Phases 1 and 2.
- Terminals are online-only in this phase. Offline sales, per-card offline limits and blocklists come in Phase 5. This is a recorded, temporary deviation from the offline-first principle, so the canteen terminal must not be used in real service until Phase 5 ships.- Merchant payable is a single system account. Paying out to canteen operators per canteen, and reporting per canteen, come with settlement in Phase 7; each sale records its canteen so the split can be made later.
- Meal sessions repeat every day, including weekends; school calendars are out of scope.
- Prices are set per item; meal plans and pre-paid meal bundles are out of scope.
- The allergen list is fixed. Free-text dietary notes are not collected, to keep data about minors to a minimum.
- Card reading on the terminal needs an Android device with a browser that supports it, served over a secure connection. Desktop testing uses the simulate-tap field.
- Transit remains daladala-only (Principle I). This feature does not touch fares or the Transit pocket.
