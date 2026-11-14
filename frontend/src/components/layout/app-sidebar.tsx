"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { BrandMark, BrandWordmark } from "@/components/brand/brand-mark";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarRail,
  SidebarSeparator,
  useSidebar,
} from "@/components/ui/sidebar";
import { demoUser } from "@/lib/demo-user";
import { isNavItemActive, primaryNav, secondaryNav, type NavItem } from "@/lib/navigation";
import { siteConfig } from "@/lib/site";

function NavMenu({ items, pathname }: { items: readonly NavItem[]; pathname: string }) {
  const { isMobile, setOpenMobile } = useSidebar();

  return (
    <SidebarMenu>
      {items.map((item) => {
        const active = isNavItemActive(item.href, pathname);
        return (
          <SidebarMenuItem key={item.href}>
            <SidebarMenuButton
              isActive={active}
              tooltip={item.title}
              className="relative h-9 data-active:font-medium data-active:before:absolute data-active:before:inset-y-1.5 data-active:before:-left-2 data-active:before:w-[3px] data-active:before:rounded-r-full data-active:before:bg-sidebar-primary group-data-[collapsible=icon]:data-active:before:hidden data-active:[&_svg]:text-sidebar-primary"
              render={
                <Link
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  onClick={() => isMobile && setOpenMobile(false)}
                />
              }
            >
              <item.icon />
              <span>{item.title}</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        );
      })}
    </SidebarMenu>
  );
}

export function AppSidebar() {
  const pathname = usePathname();

  return (
    <Sidebar collapsible="icon">
      <SidebarHeader className="h-14 justify-center px-3 group-data-[collapsible=icon]:px-2">
        <Link
          href="/"
          className="flex items-center gap-2.5 rounded-md text-sidebar-accent-foreground outline-none focus-visible:ring-2 focus-visible:ring-sidebar-ring"
          aria-label={`${siteConfig.name} overview`}
        >
          <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-white shadow-sm group-data-[collapsible=icon]:size-7">
            <BrandMark className="size-[26px] group-data-[collapsible=icon]:size-[22px]" />
          </span>
          <span className="flex min-w-0 flex-col leading-tight group-data-[collapsible=icon]:hidden">
            <BrandWordmark
              className="text-sidebar-accent-foreground"
              accentClassName="text-brand-logo-light"
            />
            <span className="truncate text-[11px] text-sidebar-foreground/70">
              Clinical Intelligence
            </span>
          </span>
        </Link>
      </SidebarHeader>

      <SidebarSeparator className="mx-0" />

      <SidebarContent>
        <SidebarGroup>
          <SidebarGroupLabel className="text-sidebar-foreground/55">Monitoring</SidebarGroupLabel>
          <SidebarGroupContent>
            <NavMenu items={primaryNav} pathname={pathname} />
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>

      <SidebarFooter className="gap-2">
        <NavMenu items={secondaryNav} pathname={pathname} />
        <SidebarSeparator className="mx-0" />
        <div className="flex items-center gap-2.5 rounded-md p-1.5 group-data-[collapsible=icon]:p-0">
          <Avatar className="size-8 after:border-white/10">
            <AvatarFallback className="bg-sidebar-accent text-xs font-medium text-sidebar-accent-foreground">
              {demoUser.initials}
            </AvatarFallback>
          </Avatar>
          <div className="flex min-w-0 flex-col leading-tight group-data-[collapsible=icon]:hidden">
            <span className="truncate text-sm font-medium text-sidebar-accent-foreground">
              {demoUser.name}
            </span>
            <span className="truncate text-xs text-sidebar-foreground/65">{demoUser.role}</span>
          </div>
        </div>
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  );
}
