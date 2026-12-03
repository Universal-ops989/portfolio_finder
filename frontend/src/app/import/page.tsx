"use client";

import { FileText, Loader2, Play, ScanSearch, Upload, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { toast } from "sonner";

import { ErrorState, PageHeader, StatTile } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Textarea } from "@/components/ui/textarea";
import { api, errorMessage, type ImportReview, type Job } from "@/lib/api";
import { cn } from "@/lib/utils";

const ACCEPT = ".csv,.tsv,.txt,.md,.json,.xlsx,.xlsm,.pdf,.docx";
const STATUS_STYLE = {
  new: "text-success",
  existing: "text-muted-foreground",
  excluded: "text-warning",
} as const;

export default function ImportPage() {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [text, setText] = useState("");
  const [dragging, setDragging] = useState(false);
  const [review, setReview] = useState<ImportReview | null>(null);
  const [rescrape, setRescrape] = useState(false);
  const [busy, setBusy] = useState<"parse" | "start" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const addFiles = (list: FileList | null) => {
    if (!list) return;
    setFiles((current) => {
      const names = new Set(current.map((f) => `${f.name}:${f.size}`));
      return [...current, ...Array.from(list).filter((f) => !names.has(`${f.name}:${f.size}`))];
    });
    setReview(null);
  };

  const parse = async () => {
    setBusy("parse");
    setError(null);
    try {
      const form = new FormData();
      files.forEach((file) => form.append("files", file));
      form.append("text", text);
      const result = await api<ImportReview>("/api/import/parse", { method: "POST", body: form });
      setReview(result);
      if (!result.items.length) toast.info("No URLs were found in the provided files or text.");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const queueable = review ? review.items.filter((i) => i.status === "new" || (rescrape && i.status === "existing")) : [];

  const start = async () => {
    setBusy("start");
    setError(null);
    try {
      const job = await api<Job>("/api/import/start", {
        method: "POST",
        json: { urls: queueable.map((i) => i.url), rescrape_existing: rescrape },
      });
      toast.success(`${job.progress.discovered} websites queued for scraping`);
      router.push(`/live?job=${job.id}`);
    } catch (err) {
      setError(errorMessage(err));
      setBusy(null);
    }
  };

  return (
    <>
      <PageHeader title="Import Files" description="Extract portfolio URLs from files or pasted text and add them to the scraping queue." />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card size="sm">
          <CardHeader>
            <CardTitle>Files</CardTitle>
            <CardDescription>CSV, Excel (.xlsx), TXT, JSON, PDF and DOCX, up to 20 MB each.</CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-3">
            <button
              type="button"
              onClick={() => input.current?.click()}
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragging(false);
                addFiles(e.dataTransfer.files);
              }}
              className={cn(
                "flex h-32 flex-col items-center justify-center gap-1.5 rounded-lg border border-dashed text-sm text-muted-foreground transition-colors hover:border-primary hover:text-foreground",
                dragging && "border-primary bg-primary/5 text-foreground",
              )}
            >
              <Upload className="size-5" />
              <span>
                Drop files here or <span className="font-medium text-primary">browse</span>
              </span>
            </button>
            <input
              ref={input}
              type="file"
              multiple
              accept={ACCEPT}
              className="sr-only"
              aria-label="Choose files to import"
              onChange={(e) => {
                addFiles(e.target.files);
                e.target.value = "";
              }}
            />
            {files.length > 0 && (
              <ul className="flex flex-col gap-1">
                {files.map((file) => {
                  const report = review?.files.find((f) => f.name === file.name);
                  return (
                    <li key={`${file.name}:${file.size}`} className="flex items-center gap-2 rounded-md border px-2 py-1.5 text-sm">
                      <FileText className="size-3.5 shrink-0 text-muted-foreground" />
                      <span className="min-w-0 flex-1 truncate">{file.name}</span>
                      {report &&
                        (report.error ? (
                          <span className="text-xs text-destructive">{report.error}</span>
                        ) : (
                          <span className="text-xs text-muted-foreground">{report.urls} URLs</span>
                        ))}
                      <span className="text-xs tabular-nums text-muted-foreground">{(file.size / 1024).toFixed(0)} KB</span>
                      <button
                        type="button"
                        aria-label={`Remove ${file.name}`}
                        className="rounded p-0.5 text-muted-foreground hover:bg-muted hover:text-foreground"
                        onClick={() => {
                          setFiles((current) => current.filter((f) => f !== file));
                          setReview(null);
                        }}
                      >
                        <X className="size-3.5" />
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader>
            <CardTitle>Paste URLs</CardTitle>
            <CardDescription>One per line or separated by commas. Bare domains such as janedoe.dev work too.</CardDescription>
          </CardHeader>
          <CardContent>
            <Textarea
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                setReview(null);
              }}
              placeholder={"https://janedoe.dev\njohnsmith.github.io/portfolio"}
              aria-label="URLs to import"
              className="h-44 resize-none font-mono text-xs"
            />
          </CardContent>
        </Card>
      </div>

      {error && <ErrorState message={error} className="mt-4" />}

      <div className="mt-4 flex justify-end">
        <Button onClick={parse} disabled={busy !== null || (files.length === 0 && !text.trim())} variant={review ? "outline" : "default"}>
          {busy === "parse" ? <Loader2 className="size-3.5 animate-spin" /> : <ScanSearch className="size-3.5" />}
          {review ? "Extract again" : "Extract URLs"}
        </Button>
      </div>

      {review && (
        <div className="mt-4 flex flex-col gap-3">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            <StatTile label="URLs found" value={String(review.counts.found)} />
            <StatTile label="New websites" value={String(review.counts.new)} />
            <StatTile label="Already in database" value={String(review.counts.existing)} />
            <StatTile label="Excluded" value={String(review.counts.excluded)} hint="not personal websites" />
            <StatTile label="Duplicates removed" value={String(review.counts.duplicates_removed)} />
          </div>

          {review.items.length > 0 && (
            <Card size="sm">
              <CardHeader>
                <CardTitle>Review</CardTitle>
                <CardDescription>Each website is scraped once, starting from its home page.</CardDescription>
              </CardHeader>
              <CardContent className="px-0">
                <ul className="max-h-80 divide-y overflow-auto border-y text-sm">
                  {review.items.map((item) => (
                    <li key={item.url} className="flex items-center gap-3 px-3 py-1.5">
                      <span className="min-w-0 flex-1 truncate font-mono text-xs">{item.url}</span>
                      {item.reason && <span className="hidden text-xs text-muted-foreground sm:inline">{item.reason}</span>}
                      <span className={cn("w-16 text-right text-xs font-medium capitalize", STATUS_STYLE[item.status])}>{item.status}</span>
                    </li>
                  ))}
                </ul>
                <div className="flex flex-wrap items-center gap-3 px-3 pt-3">
                  <label className="flex items-center gap-2 text-sm">
                    <Checkbox checked={rescrape} onCheckedChange={(checked) => setRescrape(Boolean(checked))} disabled={review.counts.existing === 0} />
                    Re-scrape websites already in the database
                  </label>
                  <Button className="ml-auto" onClick={start} disabled={busy !== null || queueable.length === 0}>
                    {busy === "start" ? <Loader2 className="size-3.5 animate-spin" /> : <Play className="size-3.5" />}
                    Scrape {queueable.length} website{queueable.length === 1 ? "" : "s"}
                  </Button>
                </div>
              </CardContent>
            </Card>
          )}
        </div>
      )}
    </>
  );
}
