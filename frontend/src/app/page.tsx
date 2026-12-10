import Link from "next/link";

const portals = [
  { name: "Wazazi / Guardians", text: "Top up Meals and Transit pockets with mobile money and check balances." },
  { name: "Shule / Schools", text: "Register students, issue cards and follow canteen meal usage." },
  { name: "Daladala", text: "Conductor terminal for student fares and operator settlement." },
];

export default function Home() {
  return (
    <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-10 px-6 py-16">
      <header className="space-y-3">
        <p className="text-sm font-medium uppercase tracking-wide text-emerald-700">Dar es Salaam</p>
        <h1 className="text-4xl font-semibold tracking-tight">Kadi Moja</h1>
        <p className="text-lg text-zinc-600">
          One card for school meals and daladala fares. Kadi moja kwa chakula shuleni na nauli ya daladala.
        </p>
      </header>
      <ul className="grid gap-4 sm:grid-cols-3">
        {portals.map((p) => (
          <li key={p.name} className="rounded-lg border border-zinc-200 p-4">
            <h2 className="font-medium">{p.name}</h2>
            <p className="mt-2 text-sm text-zinc-600">{p.text}</p>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap gap-3">
      <Link
        href="/guardian/login"
        className="rounded-md bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800"
      >
        Guardians / Wazazi →
      </Link>
      <Link
        href="/admin/students"
        className="rounded-md border border-emerald-700 px-4 py-2 text-sm font-medium text-emerald-800 hover:bg-emerald-50"
      >
        School admin / Utawala wa shule →
      </Link>
      </div>
    </main>
  );
}
