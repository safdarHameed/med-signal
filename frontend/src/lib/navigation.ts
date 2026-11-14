import {
  Bell,
  BrainCircuit,
  ChartNoAxesCombined,
  History,
  Hospital,
  LayoutDashboard,
  Settings,
  Users,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  title: string;
  href: string;
  icon: LucideIcon;
  description: string;
}

export const primaryNav: readonly NavItem[] = [
  {
    title: "Overview",
    href: "/",
    icon: LayoutDashboard,
    description: "Monitor patient status, clinical signals, and data reliability.",
  },
  {
    title: "Patients",
    href: "/patients",
    icon: Users,
    description: "Where to find patient observations: MIMIC replay stays and simulated beds.",
  },
  {
    title: "Alerts",
    href: "/alerts",
    icon: Bell,
    description: "Review prioritised, explainable alerts and track their review status.",
  },
  {
    title: "Replay",
    href: "/replay",
    icon: History,
    description:
      "Replay a completed ICU stay as information became available, using elapsed time since admission.",
  },
  {
    title: "Virtual Hospital",
    href: "/virtual-hospital",
    icon: Hospital,
    description:
      "Simulated ward fed by a local HL7 FHIR R4 test server: fictional patients, received as MedSignal polls.",
  },
  {
    title: "Analytics",
    href: "/analytics",
    icon: ChartNoAxesCombined,
    description:
      "Descriptive analytics: data received, data quality and experimental alert activity, per source.",
  },
  {
    title: "AI Assistant",
    href: "/assistant",
    icon: BrainCircuit,
    description:
      "Ask for plain-language explanations of clinical signals and data-quality findings.",
  },
];

export const secondaryNav: readonly NavItem[] = [
  {
    title: "Settings",
    href: "/settings",
    icon: Settings,
    description: "Configure monitoring preferences and review system status.",
  },
];

const allNav = [...primaryNav, ...secondaryNav];

export function isNavItemActive(href: string, pathname: string): boolean {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

export function findNavItem(pathname: string): NavItem | undefined {
  return allNav.find((item) => isNavItemActive(item.href, pathname));
}

export function getNavItem(href: string): NavItem {
  const item = allNav.find((i) => i.href === href);
  if (!item) throw new Error(`Unknown navigation route: ${href}`);
  return item;
}
