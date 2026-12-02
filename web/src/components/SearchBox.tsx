import { useEffect, useId, useRef, useState } from "react";
import { searchCatalog } from "../lib/data";
import type { SearchHit } from "../lib/types";
import { TierBadges } from "./TierBadges";

interface Props {
  onPick: (hit: SearchHit) => void;
  disabled?: boolean;
  exclude: number[];
  inputRef?: React.RefObject<HTMLInputElement | null>;
}

export function SearchBox({ onPick, disabled, exclude, inputRef }: Props) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<SearchHit[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [status, setStatus] = useState<"idle" | "loading" | "error" | "done">("idle");
  const [error, setError] = useState<string | null>(null);
  const listId = useId();
  const localRef = useRef<HTMLInputElement>(null);
  const ref = inputRef ?? localRef;
  const reqId = useRef(0);

  useEffect(() => {
    const query = q.trim();
    if (query.length < 2) {
      setHits([]);
      setStatus("idle");
      return;
    }
    const id = ++reqId.current;
    setStatus("loading");
    const t = setTimeout(() => {
      searchCatalog(query, 12)
        .then((h) => {
          if (id !== reqId.current) return;
          setHits(h.filter((x) => !exclude.includes(x.idx)));
          setActive(h.length ? 0 : -1);
          setStatus("done");
          setError(null);
        })
        .catch((e) => {
          if (id !== reqId.current) return;
          setStatus("error");
          setError(String(e?.message ?? e));
        });
    }, 120);
    return () => clearTimeout(t);
  }, [q, exclude]);

  function pick(h: SearchHit) {
    onPick(h);
    setQ("");
    setHits([]);
    setOpen(false);
    ref.current?.focus();
  }

  function onKey(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setOpen(true);
      setActive((a) => Math.min(hits.length - 1, a + 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => Math.max(0, a - 1));
    } else if (e.key === "Enter") {
      if (open && active >= 0 && hits[active]) {
        e.preventDefault();
        pick(hits[active]);
      }
    } else if (e.key === "Escape") {
      if (open) {
        e.preventDefault();
        e.stopPropagation();
        setOpen(false);
      }
    }
  }

  const showList = open && q.trim().length >= 2;
  return (
    <div className="searchbox">
      <label htmlFor={`${listId}-input`} className="searchbox-label">
        Search a song or artist
      </label>
      <div className="searchbox-field">
        <svg aria-hidden="true" viewBox="0 0 24 24" className="searchbox-icon">
          <circle cx="10.5" cy="10.5" r="6.5" fill="none" stroke="currentColor" strokeWidth="2" />
          <path d="M15.5 15.5 21 21" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
        </svg>
        <input
          id={`${listId}-input`}
          ref={ref}
          type="text"
          role="combobox"
          aria-expanded={showList}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={showList && active >= 0 ? `${listId}-opt-${active}` : undefined}
          autoComplete="off"
          spellCheck={false}
          placeholder={disabled ? "Five favorites is the maximum" : "e.g. One More Time Daft Punk"}
          disabled={disabled}
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
          onKeyDown={onKey}
          data-testid="search-input"
        />
      </div>
      {showList && (
        <ul id={listId} role="listbox" className="searchbox-list" aria-label="Matching recordings">
          {status === "loading" && hits.length === 0 && <li className="searchbox-msg">Searching…</li>}
          {status === "error" && <li className="searchbox-msg error">Search is unavailable right now ({error}). Try again in a moment.</li>}
          {status === "done" && hits.length === 0 && (
            <li className="searchbox-msg">
              No match for “{q.trim()}” in this catalog. Try the artist name alone, a shorter title, or check spelling. The catalog
              covers recordings with open data, not every commercial release.
            </li>
          )}
          {hits.map((h, i) => (
            <li
              key={h.idx}
              id={`${listId}-opt-${i}`}
              role="option"
              aria-selected={i === active}
              className={`searchbox-opt${i === active ? " active" : ""}`}
              onMouseDown={(e) => {
                e.preventDefault();
                pick(h);
              }}
              onMouseEnter={() => setActive(i)}
              data-testid="search-option"
            >
              <span className="opt-main">
                <span className="opt-title">{h.title}</span>
                <span className="opt-artist">{h.artist}</span>
              </span>
              <span className="opt-meta">
                {h.version && <span className="opt-version">{h.version}</span>}
                {h.year && <span className="opt-year">{h.year}</span>}
                <TierBadges tier={h.tier} compact />
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
