"use client";

import {
  Activity,
  Bookmark,
  Database,
  Download,
  History,
  LayoutDashboard,
  Menu,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Radar,
  Search,
  Settings,
  Sun,
  Upload,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTheme } from "next-themes";
import { useEffect, useState } from "react";
import useSWR from "swr";

import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { fetcher } from "@/lib/api";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/search", label: "New Search", icon: Search },
  { href: "/live", label: "Live Scraping", icon: Activity },
  { href: "/portfolios", label: "Portfolio Database", icon: Database },
  { href: "/saved", label: "Saved Portfolios", icon: Bookmark },
  { href: "/history", label: "Search History", icon: History },
  { href: "/import", label: "Import Files", icon: Upload },
  { href: "/export", label: "Export Data", icon: Download },
  { href: "/settings", label: "Settings", icon: Settings },
] as const;

function NavLinks({ collapsed, onNavigate }: { collapsed: boolean; onNavigate?: () => void }) {
  const pathname = usePathname();
  const { data } = useSWR<{ status: string; active_jobs: number }>("/api/health", fetcher, {
    refreshInterval: 5000,
    shouldRetryOnError: false,
  });
  return (
    <nav className="flex flex-1 flex-col gap-0.5 p-2" aria-label="Main">
      {NAV.map(({ href, label, icon: Icon }) => {
        const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
        const live = href === "/live" && (data?.active_jobs ?? 0) > 0;
        const link = (
          <Link
            key={href}
            href={href}
            onClick={onNavigate}
            aria-current={active ? "page" : undefined}
            className={cn(
              "group relative flex h-8 items-center gap-2.5 rounded-md px-2 text-sm text-muted-foreground transition-colors hover:bg-muted hover:text-foreground",
              active && "bg-primary/10 font-medium text-primary hover:bg-primary/10 hover:text-primary",
              collapsed && "justify-center px-0",
            )}
          >
            <Icon className="size-4 shrink-0" />
            {!collapsed && <span className="truncate">{label}</span>}
            {live && (
              <span
                className={cn("size-1.5 rounded-full bg-primary", collapsed ? "absolute right-1.5 top-1.5" : "ml-auto animate-pulse")}
                aria-label="A job is running"
              />
            )}
          </Link>
        );
        return collapsed ? (
          <Tooltip key={href}>
            <TooltipTrigger render={link} />
            <TooltipContent side="right">{label}</TooltipContent>
          </Tooltip>
        ) : (
          link
        );
      })}
    </nav>
  );
}

function Brand({ collapsed }: { collapsed: boolean }) {
  return (
    <Link href="/" className={cn("flex h-12 items-center gap-2 border-b px-3", collapsed && "justify-center px-0")}>
      <span className="flex size-6 items-center justify-center rounded-md bg-primary text-primary-foreground">
        <Radar className="size-3.5" />
      </span>
      {!collapsed && <span className="text-sm font-semibold tracking-tight">Portfolio Finder</span>}
    </Link>
  );
}

function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme();
  return (
    <Button
      variant="ghost"
      size="icon"
      aria-label="Toggle light and dark mode"
      onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}
    >
      <Sun className="size-4 dark:hidden" />
      <Moon className="hidden size-4 dark:block" />
    </Button>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    // Restore the user's sidebar preference after hydration.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setCollapsed(window.localStorage.getItem("sidebar-collapsed") === "1");
  }, []);

  const toggle = () => {
    setCollapsed((value) => {
      window.localStorage.setItem("sidebar-collapsed", value ? "0" : "1");
      return !value;
    });
  };
  const current = NAV.find((item) => (item.href === "/" ? pathname === "/" : pathname.startsWith(item.href)));

  return (
    <div className="flex h-full">
      <aside
        className={cn(
          "hidden shrink-0 flex-col border-r bg-sidebar transition-[width] duration-200 md:flex",
          collapsed ? "w-12" : "w-56",
        )}
      >
        <Brand collapsed={collapsed} />
        <NavLinks collapsed={collapsed} />
        <div className={cn("border-t p-2", collapsed && "flex justify-center")}>
          <Button variant="ghost" size={collapsed ? "icon" : "default"} onClick={toggle} className={cn(!collapsed && "w-full justify-start text-muted-foreground")}>
            {collapsed ? <PanelLeftOpen className="size-4" /> : <PanelLeftClose className="size-4" />}
            {!collapsed && "Collapse"}
            <span className="sr-only">Toggle sidebar</span>
          </Button>
        </div>
      </aside>

      <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
        <SheetContent side="left" className="w-60 gap-0 p-0" showCloseButton={false}>
          <SheetTitle className="sr-only">Navigation</SheetTitle>
          <Brand collapsed={false} />
          <NavLinks collapsed={false} onNavigate={() => setMobileOpen(false)} />
        </SheetContent>
      </Sheet>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-12 shrink-0 items-center gap-2 border-b bg-background px-3 md:px-5">
          <Button variant="ghost" size="icon" className="md:hidden" onClick={() => setMobileOpen(true)} aria-label="Open navigation">
            <Menu className="size-4" />
          </Button>
          <span className="text-sm font-medium">{current?.label ?? "Portfolio Finder"}</span>
          <div className="ml-auto flex items-center gap-1">
            <Button variant="outline" size="sm" nativeButton={false} render={<Link href="/search" />}>
              <Search className="size-3.5" />
              New search
            </Button>
            <ThemeToggle />
          </div>
        </header>
        <main className="min-h-0 flex-1 overflow-y-auto">
          <div className="mx-auto w-full max-w-[1400px] p-4 md:p-6">{children}</div>
        </main>
      </div>
    </div>
  );
}
