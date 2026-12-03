import type { Metadata } from "next";
import { Suspense } from "react";

import { PageHeader, TableSkeleton } from "@/components/common";
import { PortfolioTable } from "@/components/portfolio-table";
import { Card } from "@/components/ui/card";

export const metadata: Metadata = { title: "Saved Portfolios" };

export default function Page() {
  return (
    <>
      <PageHeader title="Saved Portfolios" description="Portfolios you starred for later." />
      {/* The table reads filters from the URL, which is only known in the browser. */}
      <Suspense
        fallback={
          <Card className="gap-0 py-0">
            <TableSkeleton />
          </Card>
        }
      >
        <PortfolioTable savedOnly />
      </Suspense>
    </>
  );
}
