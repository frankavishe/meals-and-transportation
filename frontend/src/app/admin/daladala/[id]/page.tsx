import { Suspense } from "react";
import { both } from "@/lib/i18n";
import OperatorView from "./operator-view";

// The operator id is only known at request time (see admin/canteens/[id]).
export default function OperatorPage({ params }: PageProps<"/admin/daladala/[id]">) {
  return (
    <Suspense fallback={<p className="text-sm text-zinc-500">{both("loading")}</p>}>
      <OperatorView params={params} />
    </Suspense>
  );
}
