/** English labels with Swahili translations. */
const dict = {
  students: ["Students", "Wanafunzi"],
  student: ["Student", "Mwanafunzi"],
  schools: ["Schools", "Shule"],
  school: ["School", "Shule"],
  guardian: ["Guardian", "Mzazi/Mlezi"],
  guardians: ["Guardians", "Wazazi/Walezi"],
  name: ["Name", "Jina"],
  fullName: ["Full name", "Jina kamili"],
  className: ["Class", "Darasa"],
  location: ["Location", "Mahali"],
  phone: ["Phone", "Simu"],
  add: ["Add", "Ongeza"],
  enrol: ["Enrol student", "Sajili mwanafunzi"],
  addSchool: ["Add school", "Ongeza shule"],
  addGuardian: ["Add guardian", "Ongeza mzazi"],
  meals: ["Meals", "Chakula"],
  transit: ["Transit", "Usafiri"],
  balances: ["Balances", "Salio"],
  card: ["Card", "Kadi"],
  cards: ["Cards", "Kadi"],
  noCard: ["No card", "Hana kadi"],
  issueCard: ["Issue card", "Toa kadi"],
  block: ["Block", "Zuia"],
  unblock: ["Unblock", "Fungua"],
  replace: ["Replace", "Badilisha"],
  transfer: ["Move between pockets", "Hamisha kati ya mifuko"],
  from: ["From", "Kutoka"],
  to: ["To", "Kwenda"],
  amount: ["Amount (TZS)", "Kiasi (TZS)"],
  authorised: ["Guardian has authorised this", "Mzazi ameidhinisha"],
  devCredit: ["Dev credit (testing only)", "Weka pesa (majaribio tu)"],
  credit: ["Credit", "Weka"],
  statement: ["Statement", "Taarifa"],
  date: ["Date", "Tarehe"],
  type: ["Type", "Aina"],
  balanceAfter: ["Balance", "Salio"],
  reverse: ["Reverse", "Rejesha"],
  reason: ["Reason", "Sababu"],
  confirm: ["Confirm", "Thibitisha"],
  cancel: ["Cancel", "Ghairi"],
  previous: ["Previous", "Iliyopita"],
  next: ["Next", "Inayofuata"],
  empty: ["Nothing yet", "Bado hakuna"],
  allSchools: ["All schools", "Shule zote"],
  search: ["Search", "Tafuta"],
  back: ["Back to students", "Rudi kwa wanafunzi"],
  loading: ["Loading…", "Inapakia…"],
  // Guardian portal and top-ups (Phase 2)
  guardianPortal: ["Guardian portal", "Lango la wazazi"],
  signIn: ["Sign in", "Ingia"],
  signOut: ["Sign out", "Toka"],
  sendCode: ["Send code", "Tuma namba ya siri"],
  code: ["6-digit code", "Namba ya siri (tarakimu 6)"],
  codeSent: ["We sent a code to your phone by SMS.", "Tumekutumia namba ya siri kwa SMS."],
  devCode: ["Dev mode: your code is", "Majaribio: namba yako ni"],
  changePhone: ["Use another number", "Tumia namba nyingine"],
  myStudents: ["My students", "Wanafunzi wangu"],
  noStudents: ["No students are linked to this number. Ask the school to add you.", "Hakuna mwanafunzi aliyeunganishwa na namba hii. Wasiliana na shule."],
  topUp: ["Top up", "Ongeza salio"],
  pocket: ["Pocket", "Mfuko"],
  payerPhone: ["Pay from (mobile money number)", "Lipa kutoka (namba ya pesa ya simu)"],
  topUpLimits: ["1,000 – 500,000 TZS per top-up", "TZS 1,000 – 500,000 kwa kila malipo"],
  pay: ["Pay", "Lipa"],
  checkPhone: ["Check your phone and enter your PIN to approve the payment.", "Angalia simu yako na weka PIN kuidhinisha malipo."],
  checkStatus: ["Check status", "Angalia hali"],
  simulateSuccess: ["Simulate success", "Iga mafanikio"],
  simulateFailure: ["Simulate failure", "Iga kushindwa"],
  topUps: ["Top-ups", "Malipo ya salio"],
  status: ["Status", "Hali"],
  PENDING: ["Pending", "Inasubiri"],
  SUCCEEDED: ["Succeeded", "Imefanikiwa"],
  FAILED: ["Failed", "Imeshindwa"],
  EXPIRED: ["Expired", "Imeisha muda"],
  allStatuses: ["All statuses", "Hali zote"],
  payer: ["Payer", "Mlipaji"],
  reference: ["Reference", "Kumbukumbu"],} as const;

export type Key = keyof typeof dict;

export function en(key: Key): string {
  return dict[key][0];
}

export function sw(key: Key): string {
  return dict[key][1];
}

/** "Meals / Chakula" for compact places like buttons and options. */
export function both(key: Key): string {
  return `${dict[key][0]} / ${dict[key][1]}`;
}
