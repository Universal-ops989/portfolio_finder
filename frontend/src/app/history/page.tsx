"use client";

import { Activity, Database, FastForward, History, MoreHorizontal, Play, RotateCw, Search, Trash2, Upload } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import useSWR from "swr";

import { EmptyState, ErrorState, JobStatusBadge, PageHeader, TableSkeleton } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, errorMessage, fetcher, type Job } from "@/lib/api";
import { formatDate, formatDuration } from "@/lib/format";

function criteriaSummary(job: Job): string {
  if (job.source === "import") return `${job.criteria.url_count ?? job.progress.discovered} imported URLs`;
  const c = job.criteria;
  const parts = [
    c.titles?.length ? c.titles.join(", ") : null,
    c.skills?.length ? `skills: ${c.skills.join(", ")}` : null,
    c.countries?.length ? c.countries.join(", ") : null,
    c.city || c.state ? [c.city, c.state].filter(Boolean).join(", ") : null,
  ].filter(Boolean);
  return parts.join(" · ") || "No criteria";
}

export default function HistoryPage() {
  const router = useRouter();
  const { data, error, isLoading, mutate } = useSWR<{ total: number; items: Job[] }>("/api/jobs?limit=200", fetcher, { refreshInterval: 5000 });

  const rerun = async (job: Job) => {
    try {
      const created = await api<Job>(`/api/jobs/${job.id}/rerun`, { method: "POST" });
      toast.success("Search started again");
      router.push(`/live?job=${created.id}`);
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };
  const continueSearch = async (job: Job) => {
    try {
      const created = await api<Job>(`/api/jobs/${job.id}/continue`, { method: "POST" });
      toast.success("Search continued", { description: "Searching for more websites with the same conditions." });
      router.push(`/live?job=${created.id}`);
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };
  const resume = async (job: Job) => {
    try {
      await api(`/api/jobs/${job.id}/resume`, { method: "POST" });
      toast.success("Job resumed");
      router.push(`/live?job=${job.id}`);
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };
  const remove = async (job: Job) => {
    if (!window.confirm(`Delete "${job.name}" and its queue? Portfolios it already found are kept.`)) return;
    try {
      await api(`/api/jobs/${job.id}`, { method: "DELETE" });
      toast.success("Job deleted");
      void mutate();
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };

  return (
    <>
      <PageHeader title="Search History" description="Every search and import, with its results. Interrupted jobs can be resumed.">
        <Button nativeButton={false} render={<Link href="/search" />}>
          <Search className="size-3.5" />
          New search
        </Button>
      </PageHeader>

      {error && <ErrorState message={errorMessage(error)} className="mb-3" />}

      <Card className="gap-0 py-0">
        {isLoading ? (
          <TableSkeleton rows={6} />
        ) : !data?.items.length ? (
          <EmptyState icon={History} title="No searches yet" description="Searches and imports you run will be listed here.">
            <Button nativeButton={false} render={<Link href="/search" />}>New search</Button>
          </EmptyState>
        ) : (
          <Table className="text-[13px]">
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead className="pl-3">Job</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Discovered</TableHead>
                <TableHead className="text-right">Valid</TableHead>
                <TableHead className="text-right">Failed</TableHead>
                <TableHead className="text-right">Duplicates</TableHead>
                <TableHead>Duration</TableHead>
                <TableHead>Started</TableHead>
                <TableHead className="w-10" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.items.map((job) => {
                const resumable = ["paused", "stopped", "failed", "pending"].includes(job.status);
                return (
                  <TableRow key={job.id}>
                    <TableCell className="max-w-96 pl-3">
                      <Link href={`/live?job=${job.id}`} className="flex items-center gap-2 font-medium hover:text-primary">
                        {job.source === "import" ? <Upload className="size-3.5 shrink-0 text-muted-foreground" /> : <Search className="size-3.5 shrink-0 text-muted-foreground" />}
                        <span className="truncate">{job.name}</span>
                      </Link>
                      <div className="truncate pl-5.5 text-xs text-muted-foreground" title={criteriaSummary(job)}>
                        {criteriaSummary(job)}
                      </div>
                    </TableCell>
                    <TableCell>
                      <JobStatusBadge status={job.status} />
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{job.progress.discovered}</TableCell>
                    <TableCell className="text-right tabular-nums">{job.progress.valid}</TableCell>
                    <TableCell className="text-right tabular-nums">{job.progress.failed + job.progress.skipped}</TableCell>
                    <TableCell className="text-right tabular-nums">{job.progress.duplicates}</TableCell>
                    <TableCell className="tabular-nums text-muted-foreground">{formatDuration(job.progress.elapsed_seconds)}</TableCell>
                    <TableCell className="whitespace-nowrap text-muted-foreground">{formatDate(job.started_at ?? job.created_at)}</TableCell>
                    <TableCell className="pr-2">
                      <DropdownMenu>
                        <DropdownMenuTrigger render={<Button variant="ghost" size="icon-sm" aria-label={`Actions for ${job.name}`} />}>
                          <MoreHorizontal className="size-4" />
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end" className="w-48">
                          <DropdownMenuItem onClick={() => router.push(`/live?job=${job.id}`)}>
                            <Activity />
                            Open monitor
                          </DropdownMenuItem>
                          <DropdownMenuItem onClick={() => router.push(`/portfolios?job=${job.id}`)}>
                            <Database />
                            View portfolios
                          </DropdownMenuItem>
                          {resumable && (
                            <DropdownMenuItem onClick={() => resume(job)}>
                              <Play />
                              {job.status === "pending" ? "Start" : "Resume"}
                            </DropdownMenuItem>
                          )}
                          {job.can_continue && (
                            <DropdownMenuItem onClick={() => continueSearch(job)}>
                              <FastForward />
                              Continue search
                            </DropdownMenuItem>
                          )}
                          {job.source === "search" && (
                            <DropdownMenuItem onClick={() => rerun(job)}>
                              <RotateCw />
                              Run again from the start
                            </DropdownMenuItem>
                          )}
                          <DropdownMenuSeparator />
                          <DropdownMenuItem variant="destructive" onClick={() => remove(job)}>
                            <Trash2 />
                            Delete
                          </DropdownMenuItem>
                        </DropdownMenuContent>
                      </DropdownMenu>
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        )}
      </Card>
    </>
  );
}
