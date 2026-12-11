import Link from "next/link";

export default function AdminLayout({ children }: LayoutProps<"/admin">) {
  return (
    <div className="flex min-h-full flex-1 flex-col bg-zinc-50">
      <header className="border-b border-zinc-200 bg-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-3">
          <Link href="/" className="font-semibold tracking-tight">
            Kadi Moja <span className="font-normal text-zinc-500">· Admin</span>
          </Link>
          <nav className="flex gap-4 text-sm">
            <Link href="/admin/students" className="text-emerald-700 hover:underline">
              Students / Wanafunzi
            </Link>
            <Link href="/admin/topups" className="text-emerald-700 hover:underline">
              Top-ups / Malipo
            </Link>
            <Link href="/admin/canteens" className="text-emerald-700 hover:underline">
              Canteens / Kantini
            </Link>
            <Link href="/admin/sales" className="text-emerald-700 hover:underline">
              Sales / Mauzo
            </Link>
            <Link href="/admin/daladala" className="text-emerald-700 hover:underline">
              Daladala
            </Link>
            <Link href="/admin/rides" className="text-emerald-700 hover:underline">
              Rides / Safari
            </Link>
            <Link href="/admin/terminals" className="text-emerald-700 hover:underline">
              Terminals / Vituo
            </Link>
          </nav>
        </div>
      </header>
      <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-8">{children}</main>
    </div>
  );
}
