import Link from "next/link";
import SignOut from "./sign-out";

export default function GuardianLayout({ children }: LayoutProps<"/guardian">) {
  return (
    <div className="flex min-h-full flex-1 flex-col bg-zinc-50">
      <header className="border-b border-zinc-200 bg-white">
        <div className="mx-auto flex max-w-3xl items-center justify-between px-6 py-3">
          <Link href="/guardian" className="font-semibold tracking-tight">
            Kadi Moja <span className="font-normal text-zinc-500">· Wazazi / Guardians</span>
          </Link>
          <SignOut />
        </div>
      </header>
      <main className="mx-auto w-full max-w-3xl flex-1 px-6 py-8">{children}</main>
    </div>
  );
}
