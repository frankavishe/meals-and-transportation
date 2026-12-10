import { Suspense } from "react";
import { both } from "@/lib/i18n";
import CanteenView from "./canteen-view";

// The canteen id is only known at request time, so the client view reads the params
// promise inside a Suspense boundary (required with cacheComponents).
export default function CanteenPage({ params }: PageProps<"/admin/canteens/[id]">) {
  return (
    <Suspense fallback={<p className="text-sm text-zinc-500">{both("loading")}</p>}>
      <CanteenView params={params} />
    </Suspense>
  );
}
