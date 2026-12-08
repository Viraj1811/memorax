"use client";

import { LogOut, Menu } from "lucide-react";
import { usePathname } from "next/navigation";

import { useAuth } from "@/components/auth/auth-provider";
import { ThemeToggle } from "@/components/layout/theme-toggle";
import { ConnectionPill } from "@/components/status/connection-pill";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { getPageTitle } from "@/config/navigation";

export function Topbar({ onOpenNav }: { onOpenNav: () => void }) {
  const pathname = usePathname();
  const { session, disconnect } = useAuth();

  return (
    <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b bg-background/90 px-4 backdrop-blur sm:px-6 lg:px-8">
      <Button
        variant="ghost"
        size="icon"
        className="lg:hidden"
        aria-label="Open navigation"
        onClick={onOpenNav}
      >
        <Menu aria-hidden="true" />
      </Button>
      <p className="font-display text-lg font-semibold tracking-tight">{getPageTitle(pathname)}</p>
      <div className="ml-auto flex items-center gap-2">
        {session ? (
          <div className="hidden items-center gap-2 rounded-md border bg-card px-2.5 py-1 text-xs sm:flex">
            <span className="font-medium text-foreground">{session.workspace.name}</span>
            <Badge variant="outline" className="px-1.5 py-0 text-[10px] uppercase">
              {session.keyRole}
            </Badge>
            <button
              type="button"
              onClick={disconnect}
              title="Disconnect workspace session"
              aria-label="Disconnect workspace"
              className="ml-0.5 rounded p-0.5 text-muted-foreground hover:bg-secondary hover:text-foreground"
            >
              <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
        ) : null}
        <ConnectionPill />
        <ThemeToggle />
      </div>
    </header>
  );
}
