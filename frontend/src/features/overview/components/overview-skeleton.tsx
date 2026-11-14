import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

/** Layout-matched placeholders so content does not jump when data arrives. */
export function MetricCardsSkeleton() {
  return (
    <section aria-label="Loading key metrics" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {Array.from({ length: 4 }, (_, i) => (
        <Card key={i} className="gap-0 py-0 shadow-xs">
          <div className="flex items-start justify-between gap-3 p-4 pl-5">
            <div className="flex flex-col gap-2.5">
              <Skeleton className="h-3.5 w-28" />
              <Skeleton className="h-8 w-12" />
            </div>
            <Skeleton className="size-9 rounded-md" />
          </div>
          <div className="border-t px-5 py-3">
            <Skeleton className="h-3 w-40" />
          </div>
        </Card>
      ))}
    </section>
  );
}

export function TableSkeleton({ rows = 6 }: { rows?: number }) {
  return (
    <div className="flex flex-col">
      <div className="flex flex-col gap-3 border-b px-4 pb-4 sm:flex-row sm:justify-between">
        <Skeleton className="h-8 w-full sm:w-72" />
        <Skeleton className="h-8 w-full sm:w-64" />
      </div>
      <div className="divide-y">
        {Array.from({ length: rows }, (_, i) => (
          <div key={i} className="flex items-center gap-6 px-4 py-3.5">
            <div className="flex w-24 flex-col gap-1.5">
              <Skeleton className="h-3.5 w-20" />
              <Skeleton className="h-3 w-16" />
            </div>
            <Skeleton className="h-6 w-20" />
            <Skeleton className="ml-auto h-3.5 w-14" />
            <Skeleton className="h-3.5 w-10" />
            <Skeleton className="hidden h-3.5 w-20 md:block" />
            <Skeleton className="hidden h-3.5 w-20 md:block" />
            <Skeleton className="hidden h-3.5 w-16 lg:block" />
          </div>
        ))}
      </div>
    </div>
  );
}

export function FeedSkeleton({ items = 4 }: { items?: number }) {
  return (
    <div className="flex flex-col">
      <div className="flex justify-between border-b px-4 pb-3">
        <Skeleton className="h-4 w-20" />
        <Skeleton className="h-7 w-[200px]" />
      </div>
      <ul className="divide-y" aria-hidden>
        {Array.from({ length: items }, (_, i) => (
          <li key={i} className="flex gap-3 px-4 py-3.5">
            <Skeleton className="size-8 rounded-md" />
            <div className="flex flex-1 flex-col gap-2">
              <Skeleton className="h-4 w-48" />
              <Skeleton className="h-3.5 w-full" />
              <Skeleton className="h-3.5 w-3/4" />
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function ChartCardSkeleton({ className, height = 260 }: { className?: string; height?: number }) {
  return (
    <Card className={className}>
      <CardHeader>
        <Skeleton className="h-4 w-44" />
        <Skeleton className="h-3.5 w-56" />
      </CardHeader>
      <CardContent>
        <Skeleton className="w-full" style={{ height }} />
      </CardContent>
    </Card>
  );
}
