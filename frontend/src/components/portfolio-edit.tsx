"use client";

import { useState } from "react";
import { toast } from "sonner";
import useSWR from "swr";

import { TagInput } from "@/components/tag-input";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { api, errorMessage, fetcher, type Facets, type PortfolioDetail } from "@/lib/api";

type TextField =
  | "full_name"
  | "professional_title"
  | "country"
  | "location"
  | "business_email"
  | "business_phone"
  | "github"
  | "linkedin"
  | "contact_page"
  | "resume_url";

const TEXT_FIELDS: { name: TextField; label: string; placeholder?: string; type?: string; wide?: boolean }[] = [
  { name: "full_name", label: "Full name" },
  { name: "professional_title", label: "Title", placeholder: "e.g. Full Stack Developer" },
  { name: "country", label: "Country", placeholder: "e.g. United States" },
  { name: "location", label: "Location", placeholder: "City, state or region" },
  { name: "business_email", label: "Business email", type: "email" },
  { name: "business_phone", label: "Business phone", type: "tel", placeholder: "+1 503 555 0142" },
  { name: "github", label: "GitHub", placeholder: "https://github.com/…" },
  { name: "linkedin", label: "LinkedIn", placeholder: "https://www.linkedin.com/in/…" },
  { name: "contact_page", label: "Contact page", placeholder: "https://…" },
  { name: "resume_url", label: "Resume", placeholder: "https://…" },
];

interface FormState {
  text: Record<TextField, string>;
  years: string;
  experience: string;
  education: string;
  skills: string[];
}

function initialState(data: PortfolioDetail): FormState {
  return {
    text: Object.fromEntries(TEXT_FIELDS.map((f) => [f.name, data[f.name] ?? ""])) as Record<TextField, string>,
    years: data.years_experience === null ? "" : String(data.years_experience),
    experience: data.experience ?? "",
    education: data.education.join("\n"),
    skills: data.skills,
  };
}

const sameList = (a: string[], b: string[]) => a.length === b.length && a.every((item, index) => item === b[index]);

/** Form for correcting a record by hand. Only the fields that changed are sent. */
export function PortfolioEditForm({
  data,
  onSaved,
  onCancel,
}: {
  data: PortfolioDetail;
  onSaved: (updated: PortfolioDetail) => void;
  onCancel: () => void;
}) {
  const [form, setForm] = useState<FormState>(() => initialState(data));
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const { data: facets } = useSWR<Facets>("/api/portfolios/facets", fetcher, { revalidateOnFocus: false });

  const changes = (): Record<string, unknown> => {
    const patch: Record<string, unknown> = {};
    for (const { name } of TEXT_FIELDS) {
      const value = form.text[name].trim();
      if (value !== (data[name] ?? "")) patch[name] = value || null;
    }
    const years = form.years.trim() === "" ? null : Number(form.years);
    if (years !== data.years_experience) patch.years_experience = years;
    if (form.experience.trim() !== (data.experience ?? "")) patch.experience = form.experience.trim() || null;
    const education = form.education.split("\n").map((line) => line.trim()).filter(Boolean);
    if (!sameList(education, data.education)) patch.education = education;
    if (!sameList(form.skills, data.skills)) patch.skills = form.skills;
    return patch;
  };

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    const patch = changes();
    if (Object.keys(patch).length === 0) {
      onCancel();
      return;
    }
    setSaving(true);
    setProblem(null);
    try {
      const updated = await api<PortfolioDetail>(`/api/portfolios/${data.id}`, { method: "PATCH", json: patch });
      toast.success("Changes saved");
      onSaved(updated);
    } catch (err) {
      setProblem(errorMessage(err)); // shown in the form: a toast would cover the buttons
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={submit} className="flex flex-col gap-4 pt-2" aria-label="Edit portfolio">
      <p className="rounded-md bg-muted px-3 py-2 text-sm text-muted-foreground">
        Fill in or correct what the scraper missed. Your values are kept when the site is re-scraped; the match score is not recalculated.
      </p>
      <div className="grid gap-x-4 gap-y-3 sm:grid-cols-2">
        {TEXT_FIELDS.map((field) => (
          <div key={field.name} className="flex flex-col gap-1.5">
            <Label htmlFor={`edit-${field.name}`}>{field.label}</Label>
            <Input
              id={`edit-${field.name}`}
              type={field.type ?? "text"}
              value={form.text[field.name]}
              placeholder={field.placeholder ?? "Unknown"}
              onChange={(e) => setForm((current) => ({ ...current, text: { ...current.text, [field.name]: e.target.value } }))}
            />
          </div>
        ))}
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="edit-years">Years of experience</Label>
          <Input id="edit-years" type="number" min={0} max={80} step={1} value={form.years} placeholder="Unknown" onChange={(e) => setForm((current) => ({ ...current, years: e.target.value }))} />
        </div>
        <div className="flex flex-col gap-1.5 sm:col-span-2">
          <Label htmlFor="edit-skills">Skills</Label>
          <TagInput id="edit-skills" value={form.skills} onChange={(skills) => setForm((current) => ({ ...current, skills }))} suggestions={facets?.skills.map((s) => s.value)} placeholder="Type a skill and press Enter" max={100} />
        </div>
        <div className="flex flex-col gap-1.5 sm:col-span-2">
          <Label htmlFor="edit-experience">Experience</Label>
          <Textarea id="edit-experience" rows={4} value={form.experience} placeholder="Unknown" onChange={(e) => setForm((current) => ({ ...current, experience: e.target.value }))} />
        </div>
        <div className="flex flex-col gap-1.5 sm:col-span-2">
          <Label htmlFor="edit-education">Education (one entry per line)</Label>
          <Textarea id="edit-education" rows={3} value={form.education} placeholder="Unknown" onChange={(e) => setForm((current) => ({ ...current, education: e.target.value }))} />
        </div>
      </div>
      <div className="sticky bottom-0 -mx-4 flex items-center justify-end gap-2 border-t bg-background px-4 py-3">
        {problem && (
          <p role="alert" className="mr-auto min-w-0 text-sm text-destructive">
            {problem}
          </p>
        )}
        <Button type="button" variant="outline" onClick={onCancel} disabled={saving}>
          Cancel
        </Button>
        <Button type="submit" disabled={saving}>
          {saving ? "Saving…" : "Save changes"}
        </Button>
      </div>
    </form>
  );
}
