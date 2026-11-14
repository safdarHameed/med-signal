import { ArrowLeft, CircleDashed, type LucideIcon } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { PageContainer, PageHeader } from "@/components/layout/page-container";
import { EmptyState } from "@/components/shared/empty-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import type { NavItem } from "@/lib/navigation";

/** Honest placeholder for routes that are outside this prototype's scope. */
export function ComingSoonPage({
  nav,
  planned,
  children,
}: {
  nav: NavItem;
  planned: string[];
  children?: ReactNode;
}) {
  const Icon: LucideIcon = nav.icon;
  return (
    <PageContainer>
      <PageHeader
        title={nav.title}
        description={nav.description}
        badge={
          <Badge variant="outline" className="gap-1 text-muted-foreground">
            <CircleDashed className="size-3" aria-hidden />
            Not in this prototype
          </Badge>
        }
      />
      <Card>
        <CardContent>
          <EmptyState
            icon={Icon}
            title="Not part of this prototype"
            description={`A dedicated ${nav.title} workspace is outside the scope of this hackathon prototype. Possible future work:`}
          >
            <ul className="mt-1 grid w-full max-w-md gap-2 text-left text-sm text-muted-foreground">
              {planned.map((item) => (
                <li key={item} className="flex items-start gap-2 rounded-md border bg-surface px-3 py-2">
                  <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-brand-teal" aria-hidden />
                  {item}
                </li>
              ))}
            </ul>
            <Button
              variant="outline"
              size="sm"
              className="mt-2"
              nativeButton={false}
              render={<Link href="/" />}
            >
              <ArrowLeft /> Back to Overview
            </Button>
          </EmptyState>
        </CardContent>
      </Card>
      {children}
    </PageContainer>
  );
}
