import Link from "next/link";

const views = [
  { href: "/gateway", label: "ESP32 gateway" },
  { href: "/legacy", label: "Legacy" },
];

export function DashboardTabs({ active }: { active: "/gateway" | "/legacy" }) {
  return (
    <nav aria-label="Dashboard views" className="flex gap-2 border-b border-slate-700 bg-[#0b1326] px-5 pt-2">
      {views.map(({ href, label }) => (
        <Link key={href} href={href} aria-current={active === href ? "page" : undefined}
          className="border-b-2 border-transparent px-4 py-2 text-sm text-slate-300 hover:text-white aria-[current=page]:border-sky-400 aria-[current=page]:text-sky-300">
          {label}
        </Link>
      ))}
    </nav>
  );
}
