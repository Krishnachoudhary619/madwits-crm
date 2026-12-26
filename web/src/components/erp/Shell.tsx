"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, ReactNode, useContext, useEffect, useState } from "react";
import { get, type Me } from "@/lib/erp";

const NAV: [string, string, (me: Me) => boolean][] = [
  ["Dashboard", "/dashboard", (m) => can(m, "Dashboard") || can(m, "Pending Work")],
  ["New Bill", "/bills/new", (m) => can(m, "New Bill")],
  ["Quotation", "/quotations", (m) => can(m, "Quotation")],
  ["Customer Search", "/customers", (m) => can(m, "Customer Search")],
  ["Vyapari Khata", "/khata", (m) => can(m, "Customer Search") || can(m, "Sales Register") || can(m, "Payments")],
  ["Sales Register", "/register", (m) => can(m, "Sales Register")],
  ["Pending Work", "/work", (m) => can(m, "Pending Work")],
  ["Payments", "/payments", (m) => can(m, "Payments")],
  ["Expenses", "/expenses", (m) => can(m, "Expenses")],
  ["Purchases", "/purchases", (m) => can(m, "Purchases")],
  ["Reports", "/reports", (m) => can(m, "Reports")],
  ["Settings", "/settings", (m) => m.is_owner],
  ["Backups", "/backups", (m) => m.is_owner],
  ["Staff Login", "/staff", (m) => m.is_owner],
  ["Cancellation Report", "/cancellations", (m) => can(m, "Cancellation Report")],
  ["Costing Tools", "/costing", () => true],
  ["Customer Reports", "/customer-reports", (m) => can(m, "Reports")],
  ["Advanced Tools", "/advanced", (m) => can(m, "Quotation") || can(m, "Pending Work") || can(m, "New Bill")],
  ["Change Password", "/password", () => true],
];

export const can = (me: Me | null, perm: string) => !!me && (me.is_owner || me.permissions.includes(perm));

const MeContext = createContext<Me | null>(null);
export const useMe = () => useContext(MeContext);

export function Shell({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const path = usePathname();
  const router = useRouter();

  useEffect(() => {
    document.body.classList.add("mw-shell");
    get<Me>("/me").then(setMe).catch(() => router.replace("/login"));
    return () => document.body.classList.remove("mw-shell");
  }, [router]);

  async function logout() {
    await fetch("/crm/api/session/logout", { method: "POST" });
    router.replace("/login");
  }

  if (!me) return <main>Loading…</main>;
  return (
    <MeContext.Provider value={me}>
      <header>
        <span className="logo-plate sm"><img src="/crm/new-madwits-logo.png" alt="MadWits" /></span>
        <b>MadWits ERP</b>
        <span style={{ marginLeft: "auto" }}>
          {me.display_name} · {me.role.charAt(0) + me.role.slice(1).toLowerCase()}
        </span>
        <button className="secondary small" onClick={() => router.refresh()}>Refresh data</button>
        <button className="secondary small" onClick={logout}>Logout</button>
      </header>
      <nav>
        {NAV.filter(([, , ok]) => ok(me)).map(([name, href]) => (
          <Link key={href} href={href} className={path === href || path.startsWith(`${href}/`) ? "on" : ""}>
            {name}
          </Link>
        ))}
      </nav>
      <main>{children}</main>
    </MeContext.Provider>
  );
}
