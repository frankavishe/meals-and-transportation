# Feature Specification: Core Ledger — Students, Cards and Pockets

**Feature Branch**: `001-core-ledger`

**Created**: 2026-12-08

**Status**: Draft

**Input**: User description: "001-core-ledger: Students, cards, MEALS/TRANSIT pockets and an append-only double-entry ledger in integer TZS. Entities: School, Student (minimal PII), Guardian, Card (NFC UID; ACTIVE/BLOCKED/REPLACED; one active card per student), Account (student MEALS and TRANSIT pockets; system accounts TOPUP_CLEARING, MERCHANT_PAYABLE, OPERATOR_PAYABLE), JournalEntry + Postings summing to zero, no UPDATE/DELETE of postings, corrections by reversal, student pockets never negative, idempotency keys on every money write, row locking for concurrency. Capabilities: create school/student/guardian, issue/block/replace card, view balances, paginated statement per pocket, guardian-authorised transfer between pockets, dev-only credit for demos. Small admin pages. No auth yet. Daladala only; no DART."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Enrol a student with two pockets (Priority: P1)

A school administrator registers their school, adds a guardian (name and phone number) and enrols a student linked to that guardian. The student automatically gets two pockets — Meals and Transit — both starting at 0 TZS.

**Why this priority**: Every later feature (top-ups, canteen, daladala fares) needs a student and their pockets to exist.

**Independent Test**: Create a school, a guardian and a student; view the student and see two pockets at 0 TZS.

**Acceptance Scenarios**:

1. **Given** a registered school and guardian, **When** the administrator enrols a student with name and class, **Then** the student appears in the school's student list with Meals = 0 TZS and Transit = 0 TZS.
2. **Given** an enrolment form missing the student's name or school, **When** it is submitted, **Then** it is rejected with a clear message and nothing is saved.

---

### User Story 2 - Money moves safely through the ledger (Priority: P1)

Staff credit a student's pocket (in this phase through a development-only credit, standing in for mobile-money top-ups that arrive in Phase 2) and see the balance and a statement line. Every movement is recorded as a balanced entry; a mistaken entry is corrected by a reversal, never edited or deleted. Repeating the same request (same idempotency key) never moves money twice.

**Why this priority**: Ledger integrity is a non-negotiable principle; all payments depend on it.

**Independent Test**: Credit 10,000 TZS to Meals, replay the same request, reverse it, and check balances and statement after each step.

**Acceptance Scenarios**:

1. **Given** a student with Meals = 0, **When** 10,000 TZS is credited to Meals, **Then** Meals = 10,000 and the statement shows one credit line of 10,000.
2. **Given** that credit was made with key K, **When** the same request with key K is sent again, **Then** the original result is returned and Meals is still 10,000.
3. **Given** key K was used, **When** a request with key K but a different amount is sent, **Then** it is rejected as a conflict and no money moves.
4. **Given** the 10,000 credit, **When** it is reversed, **Then** Meals = 0 and the statement shows both the original and the reversal.
5. **Given** an entry has already been reversed, **When** a second reversal is attempted, **Then** it is rejected.
6. **Given** any recorded entry, **When** anyone tries to change or delete it, **Then** the system refuses.

---

### User Story 3 - Issue, block and replace a card (Priority: P2)

The administrator issues an NFC card or wristband (identified by its UID) to a student, blocks it when reported lost, and replaces it with a new card. The pockets stay with the student, not the card, so the balance carries over.

**Why this priority**: Cards are how students pay, but pockets and ledger can be demonstrated without them.

**Independent Test**: Issue card A, try to issue a second active card (rejected), replace A with B, and confirm A is no longer active while the balance is unchanged.

**Acceptance Scenarios**:

1. **Given** a student with no card, **When** a card UID is issued to them, **Then** the card is ACTIVE and linked to the student.
2. **Given** a UID already used by any card, **When** someone issues it again, **Then** it is rejected.
3. **Given** a student with an active card, **When** another card is issued without replacing, **Then** it is rejected (one active card per student).
4. **Given** an active card, **When** it is blocked, **Then** its status is BLOCKED; a blocked card can be unblocked back to ACTIVE if the student has no other active card.
5. **Given** an active or blocked card, **When** it is replaced with a new UID, **Then** the old card becomes REPLACED (permanent), the new one is ACTIVE, and balances are unchanged.
6. **Given** a card UID, **When** it is looked up, **Then** the system returns its status and student.

---

### User Story 4 - Guardian-authorised transfer between pockets (Priority: P2)

A guardian asks to move money from Meals to Transit (or the reverse). The transfer is recorded as one ledger entry and only happens when guardian authorisation is confirmed and the source pocket has enough funds.

**Why this priority**: Pocket separation is a core principle; transfers are the only allowed way to cross it.

**Independent Test**: With Meals = 10,000, transfer 2,000 to Transit; then try to transfer 50,000 and see it refused.

**Acceptance Scenarios**:

1. **Given** Meals = 10,000, **When** a guardian-authorised transfer of 2,000 Meals→Transit is made, **Then** Meals = 8,000 and Transit = 2,000.
2. **Given** Meals = 8,000, **When** a transfer of 50,000 is requested, **Then** it is rejected for insufficient funds and balances are unchanged.
3. **Given** a transfer request without guardian authorisation, **When** submitted, **Then** it is rejected.
4. **Given** a transfer with the same source and destination pocket or a non-positive amount, **When** submitted, **Then** it is rejected.

---

### User Story 5 - View balances and statement (Priority: P3)

The administrator opens a student and sees both balances and a statement per pocket, newest first, page by page, optionally filtered by date range.

**Why this priority**: Visibility; the data exists from earlier stories.

**Independent Test**: After several movements, open the student's statement, page through it, and filter by date.

**Acceptance Scenarios**:

1. **Given** 30 movements on Meals, **When** the statement is opened with page size 20, **Then** the first page shows the 20 newest, with a way to get the next 10.
2. **Given** a date range, **When** the statement is filtered, **Then** only movements in that range (Dar es Salaam time) are shown.
3. Each statement line shows date/time, description/type, amount (+/−) and running or resulting balance.

### Edge Cases

- Two debits on the same pocket at the same moment that together exceed the balance: exactly one succeeds; the balance never goes below 0.
- An entry whose lines do not sum to zero, or with fewer than two lines, or a zero amount line: rejected at every layer, including direct database writes.
- Amounts with decimals or above a sane limit (e.g. > 10,000,000 TZS for one movement): rejected.
- A card is issued to a student of a different school than expected: allowed only within the student's own school (cards belong to the student).
- Transfers or credits to a student whose card is blocked: allowed (pockets belong to the student; blocking only stops card payments in later phases).
- Unknown student, card or entry IDs: clear "not found" response.
- Development credit when running outside a development environment: unavailable.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST let an administrator create a school (name, optional location/ward).
- **FR-002**: System MUST let an administrator create a guardian with name and phone number (Tanzanian format, stored normalised as +255…), unique per phone number.
- **FR-003**: System MUST let an administrator enrol a student with only: full name, class/grade, school, and linked guardian(s). No other personal data is collected.
- **FR-004**: On enrolment the system MUST create exactly one MEALS and one TRANSIT pocket for the student, each at 0 TZS.
- **FR-005**: System MUST provide system accounts: TOPUP_CLEARING, MERCHANT_PAYABLE and OPERATOR_PAYABLE (operators are daladala operators only).
- **FR-006**: All amounts MUST be whole Tanzanian shillings; fractional values are rejected.
- **FR-007**: Every money movement MUST be recorded as one entry of two or more lines that sum to exactly zero; this MUST be enforced both by the application and by the data store itself.
- **FR-008**: Recorded entries and lines MUST NOT be editable or deletable; the data store MUST refuse such changes.
- **FR-009**: Corrections MUST be made by a reversal entry that mirrors the original lines with opposite signs and references it; an entry can be reversed at most once; a reversal cannot itself be reversed.
- **FR-010**: Student pocket balances MUST NOT go below zero as a result of any movement; a movement that would cause this is rejected in full.
- **FR-011**: Every money-moving request MUST carry a client-supplied idempotency key; a repeat with the same key and same content returns the original result without moving money; the same key with different content is rejected as a conflict.
- **FR-012**: Concurrent movements on the same pocket MUST be serialised so balances stay correct.
- **FR-013**: System MUST support issuing a card by UID to a student, blocking, unblocking, and replacing it; a UID is globally unique; a student has at most one ACTIVE card; REPLACED is final.
- **FR-014**: System MUST look up a card by UID and return its status and student.
- **FR-015**: System MUST show each student's current MEALS and TRANSIT balances.
- **FR-016**: System MUST provide a paginated statement per pocket, newest first, filterable by date range, with times shown in Africa/Dar_es_Salaam.
- **FR-017**: System MUST support transferring money between a student's own MEALS and TRANSIT pockets only when guardian authorisation is indicated (actual guardian sign-in arrives in Phase 2), as one ledger entry.
- **FR-018**: System MUST provide a development-only credit that moves money from TOPUP_CLEARING into a student pocket; it MUST be unavailable outside development.
- **FR-019**: System MUST provide simple administration screens to list/create students (with school and guardian), view a student's balances, issue/block/replace cards, view the statement and use the development credit; labels in English with Swahili translations.
- **FR-020**: No transit feature, data or label may reference DART/BRT; transit is daladala only.

### Key Entities

- **School**: A school whose students use the platform. Name, optional location.
- **Guardian**: Parent or carer. Name, phone number. Linked to one or more students.
- **Student**: Minor enrolled at a school. Full name, class, school, guardians. Owns two pockets.
- **Card**: NFC card or wristband. UID, status (ACTIVE, BLOCKED, REPLACED), student, the card it replaced.
- **Account**: A balance holder: a student pocket (MEALS or TRANSIT) or a system account (TOPUP_CLEARING, MERCHANT_PAYABLE, OPERATOR_PAYABLE). Balance is derived from its lines.
- **Journal Entry**: One money movement: type (e.g. DEV_CREDIT, POCKET_TRANSFER, REVERSAL), description, idempotency key, time, optional link to the entry it reverses.
- **Posting (line)**: One signed amount on one account within an entry. Lines of an entry sum to zero.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: An administrator can enrol a student and issue their card in under 2 minutes.
- **SC-002**: In automated checks, 100% of attempts to record unbalanced, edited or deleted entries are refused.
- **SC-003**: Replaying any money request 10 times results in exactly one movement.
- **SC-004**: Under 50 simultaneous debits against one pocket, the final balance is never negative and equals the starting balance minus the successful debits.
- **SC-005**: For every student, the displayed balance equals the sum of their statement lines, and the sum of all balances in the system is exactly zero.
- **SC-006**: Balances and the first statement page appear within 2 seconds for a student with 1,000 movements.

## Assumptions

- No sign-in or roles in this phase; screens and endpoints are for local development and demos. Roles and permissions arrive in Phase 7; guardian sign-in in Phase 2.
- Guardian authorisation for transfers is represented by an explicit confirmation flag plus the guardian's identity in this phase.
- Real money only enters via mobile money in Phase 2; the development credit exists solely for demos and tests.
- System accounts are allowed to go negative (e.g. TOPUP_CLEARING represents money owed in from the provider); only student pockets have the non-negative rule.
- Sponsor-restricted funds and merchant/operator entities are introduced in later phases; their payable accounts exist now so later phases post to them.
- Maximum single movement: 10,000,000 TZS.
- Statement default page size 20, maximum 100.
