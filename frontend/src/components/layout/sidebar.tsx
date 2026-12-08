"use client";

import { X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { useAuth } from "@/components/auth/auth-provider";
import { LogoMark } from "@/components/layout/logo";
import { Button } from "@/components/ui/button";
import { NAV_GROUPS, type NavItem } from "@/config/navigation";
import { cn } from "@/lib/utils";

function NavRow({ item, active }: { item: NavItem; active: boolean }) {
  const Icon = item.icon;
  return (
    <li>
      <Link
        href={item.href}
        aria-current={active ? "page" : undefined}
        className={cn(
          "flex items-center gap-3 rounded-md px-3 py-2 text-sm transition-colors",
          active
            ? "bg-sidebar-active font-medium text-sidebar-foreground"
            : "text-sidebar-muted hover:bg-sidebar-active/60 hover:text-sidebar-foreground",
        )}
      >
        <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
        <span className="truncate">{item.label}</span>
      </Link>
    </li>
  );
}

export function SidebarContent({ onClose }: { onClose?: () => void }) {
  const pathname = usePathname();
  const { session } = useAuth();

  return (
    <div className="flex h-full flex-col bg-sidebar text-sidebar-foreground">
      <div className="flex h-14 items-center justify-between border-b border-sidebar-border px-5">
        <Link href="/dashboard" className="flex items-center gap-2.5">
          <LogoMark className="text-primary" />
          <span className="font-display text-lg font-semibold tracking-tight">MemoraX</span>
        </Link>
        {onClose ? (
          <Button
            variant="ghost"
            size="icon"
            aria-label="Close navigation"
            className="text-sidebar-muted hover:bg-sidebar-active hover:text-sidebar-foreground"
            onClick={onClose}
          >
            <X aria-hidden="true" />
          </Button>
        ) : null}
      </div>

      <nav aria-label="Primary" className="flex-1 space-y-6 overflow-y-auto px-3 py-5">
        {NAV_GROUPS.map((group) => (
          <div key={group.label}>
            <p className="px-3 pb-2 text-[11px] font-semibold uppercase tracking-wider text-sidebar-muted">
              {group.label}
            </p>
            <ul className="space-y-0.5">
              {group.items.map((item) => (
                <NavRow key={item.href} item={item} active={item.href === pathname} />
              ))}
            </ul>
          </div>
        ))}
      </nav>

      <div className="border-t border-sidebar-border px-4 py-3 text-xs text-sidebar-muted">
        {session ? (
          <div className="space-y-0.5">
            <p className="truncate font-medium text-sidebar-foreground">{session.workspace.name}</p>
            <p className="truncate font-mono text-[11px] text-sidebar-muted">
              {session.keyPrefix}... ({session.keyRole})
            </p>
          </div>
        ) : (
          <p>Not connected to a workspace.</p>
        )}
      </div>
    </div>
  );
}
