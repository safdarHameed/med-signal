import type { ReactNode } from "react";

import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

/** Card frame shared by all monitoring charts (title, description, data-source note). */
export function TrendChart({
  title,
  description,
  footnote = "Illustrative synthetic data. Not real monitoring activity.",
  children,
  className,
}: {
  title: string;
  description: string;
  footnote?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <Card className={className}>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <CardDescription>{description}</CardDescription>
      </CardHeader>
      <CardContent className="flex-1">{children}</CardContent>
      <CardFooter className="border-t bg-surface/60 py-2.5! text-xs text-muted-foreground">
        {footnote}
      </CardFooter>
    </Card>
  );
}
