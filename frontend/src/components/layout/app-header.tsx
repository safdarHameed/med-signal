"use client";

import { Bell, ChevronDown, LogOut, Settings, UserRound } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { ApiStatusIndicator } from "@/features/system-status/components/api-status-indicator";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "@/components/ui/breadcrumb";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Separator } from "@/components/ui/separator";
import { SidebarTrigger } from "@/components/ui/sidebar";
import { ALERT_CATEGORY_META } from "@/features/alerts/alert-category";
import { demoUser } from "@/lib/demo-user";
import { formatRelativeTime } from "@/lib/format";
import { findNavItem } from "@/lib/navigation";
import { siteConfig } from "@/lib/site";
import { usePolling } from "@/hooks/use-polling";
import { listAlerts } from "@/services/alerts";

function PageBreadcrumb({ pathname }: { pathname: string }) {
  const title = findNavItem(pathname)?.title ?? "Page not found";

  return (
    <Breadcrumb className="min-w-0">
      <BreadcrumbList className="flex-nowrap">
        <BreadcrumbItem className="hidden md:inline-flex">
          <BreadcrumbLink render={<Link href="/" />}>{siteConfig.name}</BreadcrumbLink>
        </BreadcrumbItem>
        <BreadcrumbSeparator className="hidden md:block" />
        <BreadcrumbItem className="min-w-0">
          <BreadcrumbPage className="truncate font-medium">{title}</BreadcrumbPage>
        </BreadcrumbItem>
      </BreadcrumbList>
    </Breadcrumb>
  );
}

const NOTIFICATION_POLL_MS = 60_000;

function fetchNewAlerts(signal: AbortSignal) {
  return listAlerts({ status: ["NEW"], sort_order: "desc", page_size: 3 }, signal);
}

/** Bell menu backed by GET /alerts?status=NEW (most recent first). */
function NotificationsMenu() {
  const { data, status } = usePolling(fetchNewAlerts, NOTIFICATION_POLL_MS);
  const total = data?.total ?? 0;
  const label =
    status === "error" && !data
      ? "Notifications (alerts unavailable)"
      : `Notifications: ${total} new alert${total === 1 ? "" : "s"}`;

  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={<Button variant="ghost" size="icon-sm" className="relative" aria-label={label} />}
      >
        <Bell />
        {total > 0 && (
          <span
            className="absolute top-1 right-1 size-2 rounded-full bg-status-critical ring-2 ring-background"
            aria-hidden
          />
        )}
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-80">
        <DropdownMenuGroup>
          <DropdownMenuLabel className="flex items-center justify-between">
            <span>New alerts</span>
            {data ? <span className="font-normal">{total} total</span> : null}
          </DropdownMenuLabel>
          {!data && status === "loading" && (
            <p className="px-1.5 py-2 text-sm text-muted-foreground">Loading…</p>
          )}
          {!data && status === "error" && (
            <p className="px-1.5 py-2 text-sm text-muted-foreground">
              Alerts are unavailable. The API could not be reached.
            </p>
          )}
          {data && data.items.length === 0 && (
            <p className="px-1.5 py-2 text-sm text-muted-foreground">No new alerts.</p>
          )}
          {data?.items.map((alert) => {
            const meta = ALERT_CATEGORY_META[alert.alert_type];
            return (
              <DropdownMenuItem
                key={alert.id}
                className="items-start gap-2.5 py-2"
                render={<Link href="/alerts" />}
              >
                <meta.icon className={`mt-0.5 ${meta.iconClass}`} aria-hidden />
                <span className="flex min-w-0 flex-col gap-0.5">
                  <span className="text-sm font-medium">
                    {meta.label} ·{" "}
                    <span className="tabular">{alert.patient_display_identifier}</span>
                  </span>
                  <span className="text-xs text-muted-foreground">
                    {formatRelativeTime(alert.triggered_at)}
                  </span>
                </span>
              </DropdownMenuItem>
            );
          })}
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem render={<Link href="/alerts" />} className="justify-center font-medium">
          View all alerts
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function UserMenu() {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={
          <Button
            variant="ghost"
            className="h-8 gap-2 px-1.5"
            aria-label={`Account menu for ${demoUser.name}`}
          />
        }
      >
        <Avatar className="size-7">
          <AvatarFallback className="bg-brand-navy text-[11px] font-medium text-white">
            {demoUser.initials}
          </AvatarFallback>
        </Avatar>
        <span className="hidden text-sm font-medium lg:inline">{demoUser.name}</span>
        <ChevronDown className="hidden size-3.5 text-muted-foreground lg:block" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-56">
        <DropdownMenuGroup>
          <DropdownMenuLabel className="flex flex-col gap-0.5">
            <span className="text-sm font-medium text-foreground">{demoUser.name}</span>
            <span className="font-normal">{demoUser.role}</span>
          </DropdownMenuLabel>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem disabled>
          <UserRound /> Profile
          <span className="ml-auto text-xs">Soon</span>
        </DropdownMenuItem>
        <DropdownMenuItem render={<Link href="/settings" />}>
          <Settings /> Settings
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem disabled>
          <LogOut /> Sign out
          <span className="ml-auto text-xs">No auth yet</span>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function AppHeader() {
  const pathname = usePathname();

  return (
    <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center gap-2 border-b bg-background/95 px-3 backdrop-blur supports-backdrop-filter:bg-background/80 sm:px-4">
      <SidebarTrigger className="-ml-1" />
      <Separator orientation="vertical" className="mr-1 h-5! self-center!" />
      <PageBreadcrumb pathname={pathname} />

      <div className="ml-auto flex flex-1 items-center justify-end gap-1.5 sm:gap-2">
        <ApiStatusIndicator />
        <NotificationsMenu />
        <UserMenu />
      </div>
    </header>
  );
}
