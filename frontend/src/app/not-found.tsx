import { ArrowLeft, Compass } from "lucide-react";
import Link from "next/link";

import { PageContainer } from "@/components/layout/page-container";
import { EmptyState } from "@/components/shared/empty-state";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";

export default function NotFound() {
  return (
    <PageContainer>
      <Card>
        <CardContent>
          <EmptyState
            icon={Compass}
            title="Page not found"
            description="The page you are looking for does not exist in this prototype."
          >
            <Button variant="outline" size="sm" nativeButton={false} render={<Link href="/" />}>
              <ArrowLeft /> Back to Overview
            </Button>
          </EmptyState>
        </CardContent>
      </Card>
    </PageContainer>
  );
}
