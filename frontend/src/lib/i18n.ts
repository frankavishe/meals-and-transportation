/** English labels with Swahili translations. Full i18n arrives with the guardian portal. */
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
} as const;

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
