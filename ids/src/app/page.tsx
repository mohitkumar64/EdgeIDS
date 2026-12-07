"use client";

import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";

const EarthIntro = dynamic(
  () => import("@/components/SplineIntro").then(module => module.SplineIntro),
  { ssr: false },
);

export default function Home() {
  const router = useRouter();
  return (
    <main className="min-h-screen bg-[#0b1326]">
      <EarthIntro show onComplete={() => router.replace("/gateway")} />
    </main>
  );
}
