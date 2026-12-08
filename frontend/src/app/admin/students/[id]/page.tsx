import { Suspense } from "react";
import { both } from "@/lib/i18n";
import StudentView from "./student-view";

// The student id is only known at request time, so the client view reads the
// params promise inside a Suspense boundary (required with cacheComponents).
export default function StudentPage({ params }: PageProps<"/admin/students/[id]">) {
  return (
    <Suspense fallback={<p className="text-sm text-zinc-500">{both("loading")}</p>}>
      <StudentView params={params} />
    </Suspense>
  );
}
