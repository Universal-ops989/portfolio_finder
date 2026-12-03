"use client";

import { Braces, Download, FileSpreadsheet, FileText, Loader2, Table2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";
import useSWR from "swr";

import { ErrorState, PageHeader } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { downloadExport, errorMessage, fetcher, toQuery, type ExportFormat, type Facets, type PortfolioFilters, type PortfolioPage } from "@/lib/api";
import { cn } from "@/lib/utils";

const FORMATS: { value: ExportFormat; label: string; description: string; icon: typeof Download }[] = [
  { value: "xlsx", label: "Excel", description: "Formatted workbook with filters, clickable links and a sheet of failed websites", icon: FileSpreadsheet },
  { value: "csv", label: "CSV", description: "One row per portfolio, for spreadsheets and CRMs", icon: Table2 },
  { value: "json", label: "JSON", description: "Structured records including projects and education", icon: Braces },
  { value: "txt", label: "Text", description: "Readable summary of each portfolio", icon: FileText },
];
const SCOPES = [
  { value: "valid", label: "Valid portfolios" },
  { value: "favorite", label: "Saved portfolios" },
  { value: "all", label: "All scraped sites (including rejected)" },
];

export default function ExportPage() {
  const [format, setFormat] = useState<ExportFormat>("xlsx");
  const [scope, setScope] = useState("valid");
  const [jobId, setJobId] = useState("any");
  const [minScore, setMinScore] = useState("");
  const [busy, setBusy] = useState(false);
  const { data: facets } = useSWR<Facets>("/api/portfolios/facets", fetcher);

  const filters: PortfolioFilters = {
    validity: scope === "valid" ? "valid" : "all",
    favorite: scope === "favorite" ? true : undefined,
    job_id: jobId === "any" ? undefined : Number(jobId),
    min_score: minScore === "" ? undefined : Number(minScore),
  };
  const { data: count, error } = useSWR<PortfolioPage>(`/api/portfolios${toQuery({ ...filters, page_size: 1 })}`, fetcher);
  const jobItems = [{ value: "any", label: "All jobs" }, ...(facets?.jobs ?? []).map((j) => ({ value: String(j.value), label: `#${j.value} · ${j.label}` }))];

  const run = async () => {
    setBusy(true);
    try {
      const exported = await downloadExport({ format, scope: "filtered", filters });
      toast.success(`Exported ${exported} portfolio${exported === 1 ? "" : "s"}`);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <PageHeader title="Export Data" description="Download results as Excel, CSV, JSON or text." />
      {error && <ErrorState message={errorMessage(error)} className="mb-4" />}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="flex flex-col gap-4">
          <Card size="sm">
            <CardHeader>
              <CardTitle>Format</CardTitle>
            </CardHeader>
            <CardContent>
              <div role="radiogroup" aria-label="Export format" className="grid gap-2 sm:grid-cols-2">
                {FORMATS.map(({ value, label, description, icon: Icon }) => (
                  <button
                    key={value}
                    type="button"
                    role="radio"
                    aria-checked={format === value}
                    onClick={() => setFormat(value)}
                    className={cn(
                      "flex items-start gap-3 rounded-lg border p-3 text-left transition-colors hover:bg-muted/50",
                      format === value && "border-primary bg-primary/5 hover:bg-primary/5",
                    )}
                  >
                    <Icon className={cn("mt-0.5 size-4 shrink-0 text-muted-foreground", format === value && "text-primary")} />
                    <span>
                      <span className="block text-sm font-medium">{label}</span>
                      <span className="block text-xs text-muted-foreground">{description}</span>
                    </span>
                  </button>
                ))}
              </div>
            </CardContent>
          </Card>

          <Card size="sm">
            <CardHeader>
              <CardTitle>What to export</CardTitle>
              <CardDescription>
                To export hand-picked rows or a more specific filter, use the Export menu in the{" "}
                <Link href="/portfolios" className="text-primary underline-offset-2 hover:underline">
                  Portfolio Database
                </Link>
                .
              </CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-3">
              <div className="flex flex-col gap-1.5">
                <Label>Records</Label>
                <Select items={SCOPES} value={scope} onValueChange={(v) => setScope(String(v))}>
                  <SelectTrigger className="w-full" aria-label="Records">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {SCOPES.map((item) => (
                      <SelectItem key={item.value} value={item.value}>
                        {item.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="flex flex-col gap-1.5">
                <Label>From job</Label>
                <Select items={jobItems} value={jobId} onValueChange={(v) => setJobId(String(v))}>
                  <SelectTrigger className="w-full" aria-label="Job">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {jobItems.map((item) => (
                      <SelectItem key={item.value} value={item.value}>
                        {item.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="export-min-score">Minimum score</Label>
                <Input
                  id="export-min-score"
                  type="number"
                  min={0}
                  max={100}
                  placeholder="Any"
                  value={minScore}
                  onChange={(e) => setMinScore(e.target.value === "" ? "" : String(Math.max(0, Math.min(100, Number(e.target.value)))))}
                />
              </div>
            </CardContent>
          </Card>
        </div>

        <Card size="sm" className="self-start">
          <CardHeader>
            <CardTitle>Summary</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-3">
            <div>
              <div className="text-3xl font-semibold tabular-nums tracking-tight">{count ? count.total.toLocaleString() : "–"}</div>
              <div className="text-sm text-muted-foreground">portfolios match</div>
            </div>
            <Button onClick={run} disabled={busy || !count?.total}>
              {busy ? <Loader2 className="size-3.5 animate-spin" /> : <Download className="size-3.5" />}
              Download {FORMATS.find((f) => f.value === format)?.label}
            </Button>
            {count?.total === 0 && <p className="text-xs text-muted-foreground">Nothing to export with these options yet.</p>}
          </CardContent>
        </Card>
      </div>
    </>
  );
}
