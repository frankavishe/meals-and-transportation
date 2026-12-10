import { Suspense } from "react";
import { both } from "@/lib/i18n";
import RouteView from "./route-view";

// The route id is only known at request time (see admin/canteens/[id]).
export default function RoutePage({ params }: PageProps<"/admin/routes/[id]">) {
  return (
    <Suspense fallback={<p className="text-sm text-zinc-500">{both("loading")}</p>}>
      <RouteView params={params} />
    </Suspense>
  );
}
