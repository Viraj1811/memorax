import {
  Activity,
  BarChart3,
  Code2,
  Database,
  History,
  LayoutDashboard,
  MessagesSquare,
  Network,
  Settings,
  ShieldAlert,
  Sparkles,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  label: string;
  icon: LucideIcon;
  href: string;
  description?: string;
}

export interface NavGroup {
  label: string;
  items: NavItem[];
}

export const NAV_GROUPS: NavGroup[] = [
  {
    label: "Workspace",
    items: [
      { label: "Overview", href: "/dashboard", icon: LayoutDashboard },
      { label: "AI Playground", href: "/playground", icon: MessagesSquare },
      { label: "Memory Explorer", href: "/memories", icon: Database },
      { label: "Knowledge Graph", href: "/graph", icon: Network },
    ],
  },
  {
    label: "Governance & Time",
    items: [
      { label: "Conflict Center", href: "/conflicts", icon: ShieldAlert },
      { label: "Time Machine", href: "/time-machine", icon: History },
      { label: "Impact Analysis", href: "/impact", icon: Activity },
    ],
  },
  {
    label: "Platform",
    items: [
      { label: "Analytics", href: "/analytics", icon: BarChart3 },
      { label: "Developer API", href: "/developer", icon: Code2 },
      { label: "Settings", href: "/settings", icon: Settings },
      { label: "Product Overview", href: "/", icon: Sparkles },
    ],
  },
];

export function getPageTitle(pathname: string): string {
  if (pathname === "/") return "MemoraX";
  for (const group of NAV_GROUPS) {
    for (const item of group.items) {
      if (item.href === pathname) return item.label;
    }
  }
  return "MemoraX";
}
