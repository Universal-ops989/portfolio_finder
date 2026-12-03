"use client";

import { BadgeCheck, CircleX, Copy, Gauge, Globe, ScanSearch, Search, Upload } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import useSWR from "swr";

import { BarList, ScoreDistributionChart, TimelineChart } from "@/components/charts";
import { EmptyState, ErrorState, JobStatusBadge, PageHeader, StatTile } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage, fetcher, type Stats } from "@/lib/api";
import { formatDate, formatNumber } from "@/lib/format";

function ChartCard({
  title,
  description,
  loading,
  empty,
  children,
}: {
  title: string;
  description: string;
  loading: boolean;
  empty: boolean;
  children: React.ReactNode;
}) {
  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <CardDescription>{description}</CardDescription>
      </CardHeader>
      <CardContent>
        {loading ? (
          <Skeleton className="h-48 w-full" />
        ) : empty ? (
          <div className="flex h-48 items-center justify-center text-sm text-muted-foreground">No data yet</div>
        ) : (
          children
        )}
      </CardContent>
    </Card>
  );
}

export default function OverviewPage() {
  const router = useRouter();
  const { data, error, isLoading } = useSWR<Stats>("/api/stats", fetcher, { refreshInterval: 5000 });
  const totals = data?.totals;
  const hasData = Boolean(totals && (totals.discovered > 0 || totals.valid_portfolios > 0));

  return (
    <>
      <PageHeader title="Overview" description="Everything discovered, scraped and classified so far.">
        <Button variant="outline" nativeButton={false} render={<Link href="/import" />}>
          <Upload className="size-3.5" />
          Import URLs
        </Button>
        <Button nativeButton={false} render={<Link href="/search" />}>
          <Search className="size-3.5" />
          New search
        </Button>
      </PageHeader>

      {error && <ErrorState message={errorMessage(error)} className="mb-4" />}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <StatTile label="Websites discovered" value={formatNumber(totals?.discovered)} icon={Globe} loading={isLoading} />
        <StatTile label="Successfully scraped" value={formatNumber(totals?.scraped)} icon={ScanSearch} loading={isLoading} />
        <StatTile
          label="Valid portfolios"
          value={formatNumber(totals?.valid_portfolios)}
          hint={totals ? `${formatNumber(totals.rejected)} rejected` : undefined}
          icon={BadgeCheck}
          loading={isLoading}
        />
        <StatTile label="Duplicate websites" value={formatNumber(totals?.duplicates)} icon={Copy} loading={isLoading} />
        <StatTile label="Failed requests" value={formatNumber(totals?.failed)} icon={CircleX} loading={isLoading} />
        <StatTile
          label="Average relevance"
          value={totals?.average_score === null || totals?.average_score === undefined ? "–" : totals.average_score.toFixed(1)}
          hint="out of 100, valid portfolios"
          icon={Gauge}
          loading={isLoading}
        />
      </div>

      {!isLoading && !error && !hasData ? (
        <Card className="mt-4">
          <EmptyState
            icon={Search}
            title="No portfolios yet"
            description="Run a search to discover portfolio websites, or import a list of URLs you already have."
          >
            <Button nativeButton={false} render={<Link href="/search" />}>Start a search</Button>
            <Button variant="outline" nativeButton={false} render={<Link href="/import" />}>Import files</Button>
          </EmptyState>
        </Card>
      ) : (
        <>
          <div className="mt-4 grid gap-3 lg:grid-cols-2">
            <ChartCard title="Results by country" description="Valid portfolios by publicly stated country" loading={isLoading} empty={!data?.by_country.length}>
              <BarList data={data?.by_country ?? []} onSelect={(label) => router.push(`/portfolios?country=${encodeURIComponent(label)}`)} />
            </ChartCard>
            <ChartCard title="Results by professional role" description="Valid portfolios by matched or stated role" loading={isLoading} empty={!data?.by_role.length}>
              <BarList data={data?.by_role ?? []} onSelect={(label) => router.push(`/portfolios?role=${encodeURIComponent(label)}`)} />
            </ChartCard>
            <ChartCard
              title="Relevance score distribution"
              description="All scraped sites by match level"
              loading={isLoading}
              empty={!data?.score_distribution.some((d) => d.count > 0)}
            >
              <ScoreDistributionChart data={data?.score_distribution ?? []} />
            </ChartCard>
            <ChartCard
              title="Portfolios found per day"
              description="Valid portfolios scraped in the last 14 days"
              loading={isLoading}
              empty={!data?.timeline.some((d) => d.count > 0)}
            >
              <TimelineChart data={data?.timeline ?? []} />
            </ChartCard>
          </div>

          <Card size="sm" className="mt-3">
            <CardHeader>
              <CardTitle>Recent jobs</CardTitle>
              <CardDescription>The latest searches and imports</CardDescription>
            </CardHeader>
            <CardContent className="px-0">
              {isLoading ? (
                <div className="px-3">
                  <Skeleton className="h-24 w-full" />
                </div>
              ) : (
                <ul className="divide-y border-t">
                  {(data?.recent_jobs ?? []).map((job) => (
                    <li key={job.id}>
                      <Link href={`/live?job=${job.id}`} className="flex items-center gap-3 px-3 py-2 text-sm hover:bg-muted/50">
                        <span className="min-w-0 flex-1 truncate font-medium">{job.name}</span>
                        <span className="hidden text-xs text-muted-foreground sm:inline">{formatDate(job.created_at)}</span>
                        <span className="w-28 text-right text-xs tabular-nums text-muted-foreground">
                          {job.progress.valid} valid / {job.progress.discovered} sites
                        </span>
                        <JobStatusBadge status={job.status} />
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </>
      )}
    </>
  );
}
