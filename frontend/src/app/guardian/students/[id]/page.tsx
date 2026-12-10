import { Suspense } from "react";
import { both } from "@/lib/i18n";
import GuardianStudentView from "./student-view";

// The id is only known at request time: the client view reads the params promise
// inside a Suspense boundary (required with cacheComponents).
export default function GuardianStudentPage({ params }: PageProps<"/guardian/students/[id]">) {
  return (
    <Suspense fallback={<p className="text-sm text-zinc-500">{both("loading")}</p>}>
      <GuardianStudentView params={params} />
    </Suspense>
  );
}
