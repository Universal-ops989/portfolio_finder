"use client";

import { ExternalLink, FileText, Mail, MapPin, Pencil, Phone, RefreshCw, Star, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import useSWR from "swr";

import { ErrorState, ScoreBadge, scoreLabel } from "@/components/common";
import { PortfolioEditForm } from "@/components/portfolio-edit";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, errorMessage, fetcher, type PortfolioDetail } from "@/lib/api";
import { formatDate, hostOf, titleCase } from "@/lib/format";
import { cn } from "@/lib/utils";

function Row({ label, source, edited, children }: { label: string; source?: string; edited?: boolean; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[120px_minmax(0,1fr)] gap-3 py-1.5 text-sm">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="min-w-0 break-words">
        {children}
        {source && (
          <a href={source} target="_blank" rel="noopener noreferrer" className="ml-2 text-xs text-muted-foreground underline-offset-2 hover:underline" title={`Found on ${source}`}>
            source
          </a>
        )}
        {edited && (
          <span className="ml-2 text-xs text-muted-foreground" title="Entered by hand; kept when the site is re-scraped">
            edited
          </span>
        )}
      </dd>
    </div>
  );
}

const unknown = <span className="text-muted-foreground">Unknown</span>;

function ExternalAnchor({ href, children }: { href: string; children?: React.ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className="text-primary underline-offset-2 hover:underline">
      {children ?? hostOf(href)}
    </a>
  );
}

export function PortfolioDetailSheet({
  id,
  editing,
  onEditingChange,
  onClose,
  onChanged,
}: {
  id: number | null;
  editing: boolean;
  onEditingChange: (editing: boolean) => void;
  onClose: () => void;
  onChanged: () => void;
}) {
  const { data, error, mutate } = useSWR<PortfolioDetail>(id !== null ? `/api/portfolios/${id}` : null, fetcher);
  const [tab, setTab] = useState("profile");
  const [busy, setBusy] = useState(false);

  const toggleFavorite = async () => {
    if (!data) return;
    try {
      await mutate(api<PortfolioDetail>(`/api/portfolios/${data.id}`, { method: "PATCH", json: { favorite: !data.favorite } }), { revalidate: false });
      onChanged();
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };
  const rescrape = async () => {
    if (!data) return;
    setBusy(true);
    try {
      const { job_id } = await api<{ job_id: number }>(`/api/portfolios/${data.id}/rescrape`, { method: "POST" });
      toast.success("Re-scrape queued", { description: `Follow it under Live Scraping (job #${job_id}).` });
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    if (!data || !window.confirm(`Delete ${data.full_name ?? hostOf(data.portfolio_url)} from the database?`)) return;
    try {
      await api(`/api/portfolios/${data.id}`, { method: "DELETE" });
      toast.success("Portfolio deleted");
      onChanged();
      onClose();
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };

  const components = Object.entries(data?.score_breakdown.components ?? {});
  const penalties = data?.score_breakdown.penalties ?? [];
  const missing = data?.score_breakdown.missing_required ?? [];
  const edited = new Set(data?.edited_fields ?? []);

  return (
    <Sheet
      open={id !== null}
      onOpenChange={(open) => {
        if (!open) {
          onClose();
          setTab("profile");
        }
      }}
    >
      <SheetContent side="right" className="w-full gap-0 overflow-hidden p-0 data-[side=right]:sm:max-w-2xl">
        <SheetHeader className="border-b p-4 pr-12">
          {data ? (
            <>
              <div className="flex items-start gap-3">
                <div className="min-w-0 flex-1">
                  <SheetTitle className="truncate text-base">{data.full_name ?? hostOf(data.portfolio_url)}</SheetTitle>
                  <SheetDescription className="truncate">
                    {data.professional_title ?? "Title unknown"}
                    {data.location && (
                      <span className="ml-2 inline-flex items-center gap-1">
                        <MapPin className="size-3" />
                        {data.location}
                      </span>
                    )}
                  </SheetDescription>
                </div>
                <div className="flex flex-col items-end gap-1">
                  <ScoreBadge score={data.match_score} className="h-6 min-w-10 text-sm" />
                  <span className="text-xs text-muted-foreground">{scoreLabel(data.match_score)}</span>
                </div>
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                <Button size="sm" nativeButton={false} render={<a href={data.portfolio_url} target="_blank" rel="noopener noreferrer" />}>
                  <ExternalLink className="size-3.5" />
                  Visit site
                </Button>
                <Button size="sm" variant="outline" onClick={toggleFavorite} aria-pressed={data.favorite}>
                  <Star className={cn("size-3.5", data.favorite && "fill-current text-primary")} />
                  {data.favorite ? "Saved" : "Save"}
                </Button>
                <Button size="sm" variant={editing ? "secondary" : "outline"} onClick={() => onEditingChange(!editing)} aria-pressed={editing}>
                  <Pencil className="size-3.5" />
                  Edit
                </Button>
                <Button size="sm" variant="outline" onClick={rescrape} disabled={busy}>
                  <RefreshCw className={cn("size-3.5", busy && "animate-spin")} />
                  Re-scrape
                </Button>
                <Button size="sm" variant="destructive" onClick={remove}>
                  <Trash2 className="size-3.5" />
                  Delete
                </Button>
              </div>
            </>
          ) : (
            <>
              <SheetTitle className="sr-only">Portfolio details</SheetTitle>
              <SheetDescription className="sr-only">Loading</SheetDescription>
              {error ? <ErrorState message={errorMessage(error)} /> : <Skeleton className="h-16 w-full" />}
            </>
          )}
        </SheetHeader>

        {data && (
          <Tabs
            value={editing ? "profile" : tab}
            onValueChange={(value) => {
              setTab(String(value));
              if (editing) onEditingChange(false);
            }}
            className="flex min-h-0 flex-1 flex-col gap-0"
          >
            <TabsList className="mx-4 mt-3 self-start">
              <TabsTrigger value="profile">Profile</TabsTrigger>
              <TabsTrigger value="projects">Projects ({data.projects.length})</TabsTrigger>
              <TabsTrigger value="score">Match score</TabsTrigger>
              <TabsTrigger value="preview">Preview</TabsTrigger>
            </TabsList>

            <TabsContent value="profile" className={cn("min-h-0 flex-1 overflow-y-auto px-4 pt-2", editing ? "pb-0" : "pb-6")}>
              {editing ? (
                <PortfolioEditForm
                  key={data.id}
                  data={data}
                  onCancel={() => onEditingChange(false)}
                  onSaved={(updated) => {
                    void mutate(updated, { revalidate: false });
                    onChanged();
                    onEditingChange(false);
                  }}
                />
              ) : (
                <>
              {!data.is_portfolio && (
                <p className="mb-2 rounded-md bg-muted px-3 py-2 text-sm text-muted-foreground">
                  This site was not accepted as a valid portfolio
                  {missing.length ? ` (missing required: ${missing.map(titleCase).join(", ")})` : " (score below the minimum or flagged content)"}.
                </p>
              )}
              <dl className="divide-y">
                <Row label="Portfolio URL" source={data.source_url ?? undefined}>
                  <ExternalAnchor href={data.portfolio_url}>{data.portfolio_url}</ExternalAnchor>
                </Row>
                <Row label="Full name" source={data.sources.full_name} edited={edited.has("full_name")}>{data.full_name ?? unknown}</Row>
                <Row label="Title" source={data.sources.professional_title} edited={edited.has("professional_title")}>{data.professional_title ?? unknown}</Row>
                <Row label="Country" source={data.sources.country} edited={edited.has("country")}>{data.country ?? unknown}</Row>
                <Row label="Location" source={data.sources.location} edited={edited.has("location")}>{data.location ?? unknown}</Row>
                <Row label="Experience" source={data.sources.experience} edited={edited.has("experience") || edited.has("years_experience")}>
                  {data.years_experience !== null && <span className="font-medium">{data.years_experience}+ years. </span>}
                  {data.experience ?? (data.years_experience === null ? unknown : null)}
                </Row>
                <Row label="Education" source={data.sources.education} edited={edited.has("education")}>
                  {data.education.length ? (
                    <ul className="list-inside list-disc">
                      {data.education.map((line) => (
                        <li key={line}>{line}</li>
                      ))}
                    </ul>
                  ) : (
                    unknown
                  )}
                </Row>
                <Row label="Business email" source={data.sources.business_email} edited={edited.has("business_email")}>
                  {data.business_email ? (
                    <a href={`mailto:${data.business_email}`} className="inline-flex items-center gap-1 text-primary hover:underline">
                      <Mail className="size-3.5" />
                      {data.business_email}
                    </a>
                  ) : (
                    unknown
                  )}
                </Row>
                <Row label="Business phone" source={data.sources.business_phone} edited={edited.has("business_phone")}>
                  {data.business_phone ? (
                    <a href={`tel:${data.business_phone.replace(/[^+\d]/g, "")}`} className="inline-flex items-center gap-1 text-primary hover:underline">
                      <Phone className="size-3.5" />
                      {data.business_phone}
                    </a>
                  ) : (
                    unknown
                  )}
                </Row>
                <Row label="GitHub" source={data.sources.github} edited={edited.has("github")}>
                  {data.github ? (
                    <ExternalAnchor href={data.github}>{data.github.replace("https://", "")}</ExternalAnchor>
                  ) : (
                    unknown
                  )}
                </Row>
                <Row label="LinkedIn" source={data.sources.linkedin} edited={edited.has("linkedin")}>
                  {data.linkedin ? (
                    <ExternalAnchor href={data.linkedin}>{data.linkedin.replace("https://www.", "")}</ExternalAnchor>
                  ) : (
                    unknown
                  )}
                </Row>
                <Row label="Contact page" source={undefined}>{data.contact_page ? <ExternalAnchor href={data.contact_page} /> : unknown}</Row>
                <Row label="Resume" source={data.sources.resume_url} edited={edited.has("resume_url")}>
                  {data.resume_url ? (
                    <span className="inline-flex items-center gap-1">
                      <FileText className="size-3.5" />
                      <ExternalAnchor href={data.resume_url} />
                    </span>
                  ) : (
                    unknown
                  )}
                </Row>
                <Row label="Skills" source={data.sources.skills} edited={edited.has("skills")}>
                  {data.skills.length ? (
                    <span className="flex flex-wrap gap-1">
                      {data.skills.map((skill) => (
                        <Badge key={skill} variant="secondary">
                          {skill}
                        </Badge>
                      ))}
                    </span>
                  ) : (
                    unknown
                  )}
                </Row>
                <Row label="Website status">{titleCase(data.website_status)}</Row>
                <Row label="Scraped">
                  {formatDate(data.scraped_at)} · {data.pages_scraped.length} page{data.pages_scraped.length === 1 ? "" : "s"}
                  {data.rendered_with === "browser" && " · JavaScript rendered"}
                  {data.extraction_method === "rules+ai" && " · AI assisted"}
                </Row>
                <Row label="Pages read">
                  <ul className="flex flex-col gap-0.5">
                    {data.pages_scraped.map((page) => (
                      <li key={page.url} className="flex gap-2">
                        <span className="w-20 shrink-0 text-xs capitalize text-muted-foreground">{page.kind}</span>
                        <ExternalAnchor href={page.url}>{page.url}</ExternalAnchor>
                      </li>
                    ))}
                  </ul>
                </Row>
              </dl>
                </>
              )}
            </TabsContent>

            <TabsContent value="projects" className="min-h-0 flex-1 overflow-y-auto px-4 pb-6 pt-3">
              {data.projects.length === 0 ? (
                <p className="py-8 text-center text-sm text-muted-foreground">No projects were found on this site.</p>
              ) : (
                <ul className="flex flex-col gap-2">
                  {data.projects.map((project) => (
                    <li key={project.name} className="rounded-md border p-3">
                      <div className="flex items-start justify-between gap-2">
                        <span className="text-sm font-medium">{project.name}</span>
                        {project.url && (
                          <a href={project.url} target="_blank" rel="noopener noreferrer" aria-label={`Open ${project.name}`} className="text-muted-foreground hover:text-foreground">
                            <ExternalLink className="size-3.5" />
                          </a>
                        )}
                      </div>
                      {project.description && <p className="mt-1 text-sm text-muted-foreground">{project.description}</p>}
                    </li>
                  ))}
                </ul>
              )}
            </TabsContent>

            <TabsContent value="score" className="min-h-0 flex-1 overflow-y-auto px-4 pb-6 pt-3">
              <p className="mb-3 text-sm text-muted-foreground">
                {data.match_score} of 100 · {scoreLabel(data.match_score)}. The score adds up the components below and subtracts penalties.
              </p>
              <ul className="flex flex-col gap-2.5">
                {components.map(([name, component]) => (
                  <li key={name}>
                    <div className="mb-1 flex items-baseline justify-between gap-2 text-sm">
                      <span className="font-medium">{titleCase(name)}</span>
                      <span className="tabular-nums text-muted-foreground">
                        {component.score} / {component.max}
                      </span>
                    </div>
                    <div className="h-1.5 overflow-hidden rounded-full bg-muted">
                      <div className="h-full rounded-full bg-primary" style={{ width: `${(100 * component.score) / component.max}%` }} />
                    </div>
                    <p className="mt-1 text-xs text-muted-foreground">{component.note}</p>
                  </li>
                ))}
              </ul>
              {penalties.length > 0 && (
                <div className="mt-4">
                  <h3 className="mb-1 text-sm font-medium">Penalties</h3>
                  <ul className="flex flex-col gap-1 text-sm">
                    {penalties.map((penalty) => (
                      <li key={penalty.reason} className="flex justify-between gap-3">
                        <span>{penalty.reason}</span>
                        <span className="shrink-0 tabular-nums text-destructive">−{penalty.points}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </TabsContent>

            <TabsContent value="preview" className="flex min-h-0 flex-1 flex-col px-4 pb-4 pt-3">
              <p className="mb-2 text-xs text-muted-foreground">
                Live preview of {hostOf(data.portfolio_url)}. Some sites do not allow being embedded; use “Visit site” if this stays blank.
              </p>
              {tab === "preview" && (
                <iframe
                  title={`Preview of ${data.portfolio_url}`}
                  src={data.portfolio_url}
                  sandbox="allow-scripts allow-same-origin"
                  referrerPolicy="no-referrer"
                  loading="lazy"
                  className="min-h-0 w-full flex-1 rounded-md border bg-white"
                />
              )}
            </TabsContent>
          </Tabs>
        )}
      </SheetContent>
    </Sheet>
  );
}
