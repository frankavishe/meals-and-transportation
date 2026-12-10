# Feature Specification: Mobile-Money Top-ups and Guardian Portal

**Feature Branch**: `002-topups-clickpesa`

**Created**: 2026-12-08

**Status**: Draft

**Input**: User description: "002-topups-clickpesa: Mobile-money top-ups through ClickPesa (USSD push: M-Pesa, Mixx by Yas, Airtel Money, HaloPesa) behind a PaymentProvider adapter with a mock for local dev, plus a guardian portal. Guardians sign in with phone OTP (SMS mocked in dev; real SMS in Phase 6) and see only their linked students. A guardian tops up a student's MEALS or TRANSIT pocket from a payer phone; the top-up is PENDING until a signature-verified ClickPesa webhook (or status poll) confirms it, then exactly one TOPUP ledger entry credits the pocket (TOPUP_CLEARING -> pocket). Failed/expired top-ups never post. Duplicate webhooks are no-ops. Limits: min 1,000 TZS, max 500,000 TZS. Guardian can also do the guardian-authorised pocket transfer and view the statement. School admin gets a read-only top-up list. Guardians only (no sponsors this phase). Provider fees out of scope (gross credited; settlement in Phase 7)."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Guardian signs in and sees only their students (Priority: P1)

A guardian opens the guardian portal, enters the phone number the school registered for them, receives a one-time code and enters it. They then see the students linked to them, each with the current Meals and Transit balance. They never see any other family's students.

**Why this priority**: Top-ups and statements are personal financial data about minors. Nothing else in this phase can be shown to a guardian until access is restricted to their own students.

**Independent Test**: Register two guardians, each linked to a different student. Sign in as the first guardian and confirm that only their student is listed, and that opening the other student is refused.

**Acceptance Scenarios**:

1. **Given** a guardian registered with phone 0712345678, **When** they request a code and enter it correctly within 5 minutes, **Then** they are signed in and see their linked students with Meals and Transit balances.
2. **Given** a signed-in guardian A, **When** they try to open guardian B's student, **Then** the system answers as if the student does not exist.
3. **Given** a phone number that belongs to no guardian, **When** a code is requested, **Then** the response looks the same as for a known number, which does not reveal whether the number is registered, and no sign-in is possible.
4. **Given** a code entered wrongly 5 times, or entered after it expired, **When** the guardian tries again with that code, **Then** sign-in is refused and they must request a new code.

---

### User Story 2 - Guardian tops up a pocket with mobile money (Priority: P1)

A signed-in guardian chooses a student and a pocket (Meals or Transit), enters an amount and the mobile-money number to pay from, and confirms. Their phone shows a mobile-money payment prompt (USSD push), and they approve it with their PIN. When the payment provider confirms success, the pocket is credited exactly once and the top-up appears in the statement. If the payment fails or is never approved, no money is credited and the guardian sees why.

**Why this priority**: This is the only way real money enters the system. Canteen and daladala payments in later phases depend on it.

**Independent Test**: With the mock provider, start a 5,000 TZS Meals top-up, simulate success, and see Meals rise by 5,000. Simulate success again and see no change. Start another top-up, simulate failure, and see no change.

**Acceptance Scenarios**:

1. **Given** a student with Meals = 0, **When** the guardian tops up 5,000 TZS to Meals and the provider confirms success, **Then** Meals = 5,000 and the statement shows one top-up credit of 5,000.
2. **Given** that confirmed top-up, **When** the provider sends the same confirmation again, **Then** Meals is still 5,000 and no second credit appears.
3. **Given** a pending top-up, **When** the provider reports failure (for example insufficient funds or the payer cancelled), **Then** the top-up shows as failed with the reason and no balance changes.
4. **Given** a pending top-up that has not been confirmed within the timeout, **When** the guardian or the system checks its status and the provider still has no success, **Then** it becomes expired and never credits.
5. **Given** an amount below 1,000 TZS or above 500,000 TZS, **When** the guardian submits, **Then** it is rejected with a message stating the limits, and no payment prompt is sent.
6. **Given** the guardian double-taps "Pay" (the same request is sent twice), **When** both arrive, **Then** only one top-up and one payment prompt are created.
7. **Given** a confirmation message whose signature does not verify, **When** it arrives, **Then** it is rejected and nothing changes.

---

### User Story 3 - Guardian views the statement and moves money between pockets (Priority: P2)

A signed-in guardian opens a student's page to see each pocket's statement (top-ups, transfers, reversals) and their pending or failed top-ups. They can move money between the student's Meals and Transit pockets. The transfer is authorised by them as a linked guardian.

**Why this priority**: Guardians need to see where money went. The pocket transfer already exists for administrators; this phase gives it to the person who authorises it.

**Independent Test**: After a successful top-up, move 2,000 TZS from Meals to Transit as the guardian and check both balances and the statement.

**Acceptance Scenarios**:

1. **Given** Meals = 5,000, **When** the guardian moves 2,000 to Transit, **Then** Meals = 3,000 and Transit = 2,000, and each pocket's statement shows the transfer.
2. **Given** Meals = 1,000, **When** the guardian tries to move 2,000, **Then** it is refused for insufficient funds and nothing changes.

---

### User Story 4 - School administrator reviews top-ups (Priority: P3)

A school administrator opens a list of top-ups showing the student, guardian, pocket, amount, status and time, and can filter it by status. The list is read-only.

**Why this priority**: It supports parents' questions ("I paid but don't see it") and prepares for reconciliation in Phase 7.

**Independent Test**: After one successful and one failed top-up, the admin list shows both, and filtering by "failed" shows only one.

**Acceptance Scenarios**:

1. **Given** top-ups in several states, **When** the administrator filters by status, **Then** only top-ups in that state are listed, newest first.

### Edge Cases

- The success confirmation arrives after the top-up was marked expired. The confirmed payment must not be lost: it is credited once, and the late confirmation is recorded on the top-up.
- The payment provider cannot be reached when the top-up starts. The top-up is marked failed straight away and no credit is possible.
- Two identical confirmations arrive at the same moment. Exactly one credit is made.
- A confirmation refers to an unknown order reference. It is acknowledged and logged, and nothing changes.
- A confirmation reports an amount different from the top-up. It is not credited; the top-up is flagged failed with reason "amount mismatch" for manual review.
- The payer number belongs to a different person than the guardian, such as a relative paying. This is allowed: the payer number is recorded and the guardian who initiated the top-up owns it.
- A guardian's link to the student is removed after a top-up starts. A pending top-up that is later confirmed still credits the student, because the money was paid.
- Someone repeatedly requests codes for one phone number. Code requests are rate-limited per number.

## Requirements *(mandatory)*

### Functional Requirements

**Guardian access**

- **FR-001**: Guardians MUST sign in with their registered phone number and a 6-digit one-time code that is valid for 5 minutes and single-use.
- **FR-002**: A code MUST be locked after 5 wrong attempts, and code requests MUST be limited to 3 per phone number per 10 minutes.
- **FR-003**: The response to a code request MUST NOT reveal whether the phone number is registered.
- **FR-004**: In development, the code MUST be shown to the developer instead of sent by SMS. Real SMS delivery is out of scope until Phase 6.
- **FR-005**: A signed-in session MUST expire after 12 hours.
- **FR-006**: A guardian MUST only be able to see, top up, or transfer for students linked to them. Any other student MUST be answered as not found.

**Top-ups**

- **FR-007**: A guardian MUST be able to start a top-up by choosing a linked student, a pocket (Meals or Transit), a whole-shilling amount from 1,000 to 500,000 TZS, and a Tanzanian mobile-money number to pay from.
- **FR-008**: Starting a top-up MUST require an idempotency key. Repeating the same key with the same details returns the original top-up; the same key with different details is rejected as a conflict.
- **FR-009**: Starting a top-up MUST record it as pending and ask the payment provider to send a payment prompt to the payer number. Supported networks are M-Pesa, Mixx by Yas, Airtel Money and HaloPesa.
- **FR-010**: Confirmations from the payment provider MUST have their signature verified before anything changes. Unverified confirmations MUST be rejected.
- **FR-011**: A confirmed successful top-up MUST credit the chosen pocket by the full amount through exactly one balanced ledger entry (top-up clearing to the student pocket). This must hold no matter how many times or how concurrently the confirmation arrives.
- **FR-012**: Failed, cancelled or expired top-ups MUST NOT credit any pocket.
- **FR-013**: Pending top-ups older than 30 minutes MUST become expired when they are next checked, unless the provider reports success at that check.
- **FR-014**: A guardian MUST be able to check a pending top-up's status. The system then asks the provider for the latest state.
- **FR-015**: Each top-up MUST record its status (pending, succeeded, failed or expired), the provider's transaction reference, and a failure reason where one applies.
- **FR-016**: The payment provider MUST be swappable. In local development a mock provider MUST stand in for ClickPesa, and a developer MUST be able to simulate success or failure through the same confirmation path a real provider uses.

**Statement, transfers and admin**

- **FR-017**: Guardians MUST be able to view each linked student's balances, per-pocket statement and top-up history.
- **FR-018**: Guardians MUST be able to move money between a linked student's pockets. The transfer is recorded as authorised by that guardian and follows the Phase 1 rules: whole TZS, no overdraft, idempotent.
- **FR-019**: School administrators MUST be able to list top-ups with a status filter, newest first. The list is read-only.

### Key Entities

- **Top-up**: a guardian's request to fund one student pocket from a mobile-money number. It has an amount, a pocket, the payer number, the provider, a unique order reference, a status, the provider's transaction reference, a failure reason and timestamps. A successful top-up links to exactly one ledger entry.
- **One-time code**: a short-lived sign-in code for a guardian's phone. It is stored only in hashed form and carries an expiry, an attempt count and a consumed flag.
- **Guardian session**: proof that a guardian has signed in. It is valid for 12 hours and identifies exactly one guardian.
- **Ledger entry (existing)**: gains a new type, *top-up*. Its postings debit top-up clearing and credit the student pocket.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A guardian can sign in and start a top-up in under 2 minutes from opening the portal.
- **SC-002**: After the provider confirms a payment, the new balance is visible to the guardian within 5 seconds.
- **SC-003**: Across repeated and concurrent delivery of the same confirmation, the number of credits per successful top-up is exactly 1, and failed or expired top-ups give 0 credits.
- **SC-004**: 0 confirmations with an invalid signature change any data.
- **SC-005**: A guardian can never view or act on a student who is not linked to them (0 cross-family access in tests).
- **SC-006**: The sum of all ledger balances remains 0 after any mix of top-ups, transfers and failures.

## Assumptions

- Guardians are already registered and linked to students by the school (Phase 1). Self-registration is out of scope.
- Only guardians top up in this phase. Sponsors and sponsor-restricted funds come in a later phase.
- Provider fees are out of scope. The pocket is credited with the gross amount, and fee accounting and settlement come in Phase 7.
- Top-up clearing is the system account that represents money held at the payment provider. Reconciliation against provider reports comes in Phase 7.
- Staff roles and permissions for the admin list arrive in Phase 7. Until then the admin pages stay unauthenticated, as in Phase 1, for local use only.
- The 30-minute expiry, the 1,000 to 500,000 TZS limits and the rate limits are configurable defaults.
- Phone numbers are Tanzanian mobile numbers, accepted as 07XXXXXXXX, 06XXXXXXXX or 255XXXXXXXXX and stored in one normalised form.
- Transit remains daladala-only (Principle I). This feature does not touch fares.
