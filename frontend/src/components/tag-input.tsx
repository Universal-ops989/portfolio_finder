"use client";

import { X } from "lucide-react";
import { useId, useMemo, useRef, useState } from "react";

import { cn } from "@/lib/utils";

/** Multi-value input: type and press Enter or comma, or pick a suggestion. */
export function TagInput({
  value,
  onChange,
  suggestions = [],
  placeholder,
  id,
  allowCustom = true,
  max,
}: {
  value: string[];
  onChange: (next: string[]) => void;
  suggestions?: string[];
  placeholder?: string;
  id?: string;
  allowCustom?: boolean;
  max?: number;
}) {
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [highlight, setHighlight] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const listId = useId();

  const matches = useMemo(() => {
    const chosen = new Set(value.map((v) => v.toLowerCase()));
    const needle = text.trim().toLowerCase();
    const pool = suggestions.filter((s) => !chosen.has(s.toLowerCase()));
    if (!needle) return pool.slice(0, 8);
    const starts = pool.filter((s) => s.toLowerCase().startsWith(needle));
    const contains = pool.filter((s) => !s.toLowerCase().startsWith(needle) && s.toLowerCase().includes(needle));
    return [...starts, ...contains].slice(0, 8);
  }, [suggestions, text, value]);

  const add = (raw: string) => {
    const items = raw.split(",").map((s) => s.trim()).filter(Boolean);
    if (!items.length) return;
    const next = [...value];
    for (const item of items) {
      const canonical = suggestions.find((s) => s.toLowerCase() === item.toLowerCase()) ?? (allowCustom ? item : null);
      if (canonical && !next.some((v) => v.toLowerCase() === canonical.toLowerCase()) && (!max || next.length < max)) {
        next.push(canonical);
      }
    }
    onChange(next);
    setText("");
    setHighlight(0);
  };

  return (
    <div className="relative">
      <div
        className="flex min-h-8 w-full flex-wrap items-center gap-1 rounded-lg border border-input bg-transparent px-1.5 py-1 text-sm transition-colors focus-within:border-ring focus-within:ring-3 focus-within:ring-ring/50 dark:bg-input/30"
        onClick={() => inputRef.current?.focus()}
      >
        {value.map((tag) => (
          <span key={tag} className="inline-flex h-5 items-center gap-0.5 rounded bg-secondary pl-1.5 pr-0.5 text-xs font-medium text-secondary-foreground">
            {tag}
            <button
              type="button"
              aria-label={`Remove ${tag}`}
              className="rounded p-0.5 text-muted-foreground hover:bg-foreground/10 hover:text-foreground"
              onClick={(event) => {
                event.stopPropagation();
                onChange(value.filter((v) => v !== tag));
              }}
            >
              <X className="size-3" />
            </button>
          </span>
        ))}
        <input
          ref={inputRef}
          id={id}
          value={text}
          role="combobox"
          aria-expanded={open && matches.length > 0}
          aria-controls={listId}
          aria-autocomplete="list"
          autoComplete="off"
          placeholder={value.length ? "" : placeholder}
          className="h-5 min-w-24 flex-1 bg-transparent px-1 outline-none placeholder:text-muted-foreground"
          onChange={(event) => {
            const next = event.target.value;
            if (next.endsWith(",")) add(next);
            else {
              setText(next);
              setOpen(true);
              setHighlight(0);
            }
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => {
            setOpen(false);
            if (text.trim() && allowCustom) add(text);
          }}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              event.preventDefault();
              if (open && matches[highlight] && (text.trim() || !allowCustom)) add(matches[highlight]);
              else if (text.trim()) add(text);
            } else if (event.key === "ArrowDown") {
              event.preventDefault();
              setOpen(true);
              setHighlight((h) => Math.min(h + 1, matches.length - 1));
            } else if (event.key === "ArrowUp") {
              event.preventDefault();
              setHighlight((h) => Math.max(h - 1, 0));
            } else if (event.key === "Escape") {
              setOpen(false);
            } else if (event.key === "Backspace" && !text && value.length) {
              onChange(value.slice(0, -1));
            }
          }}
        />
      </div>
      {open && matches.length > 0 && (
        <ul
          id={listId}
          role="listbox"
          className="absolute z-30 mt-1 max-h-56 w-full overflow-auto rounded-lg bg-popover p-1 text-sm text-popover-foreground shadow-md ring-1 ring-foreground/10"
        >
          {matches.map((option, index) => (
            <li
              key={option}
              role="option"
              aria-selected={index === highlight}
              className={cn("cursor-default rounded-md px-2 py-1", index === highlight && "bg-accent text-accent-foreground")}
              onMouseEnter={() => setHighlight(index)}
              onMouseDown={(event) => {
                event.preventDefault();
                add(option);
              }}
            >
              {option}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
