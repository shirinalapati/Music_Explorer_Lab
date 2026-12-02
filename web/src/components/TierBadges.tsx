import { TIER_AUDIO, TIER_COLISTEN, TIER_TAGS } from "../lib/types";

const TIERS = [
  { flag: TIER_AUDIO, label: "Audio features", long: "Measured audio features (AcousticBrainz)", cls: "audio" },
  { flag: TIER_COLISTEN, label: "Listeners", long: "Independent co-listening (ListenBrainz)", cls: "colisten" },
  { flag: TIER_TAGS, label: "Tags", long: "Descriptive tags only (MusicBrainz)", cls: "tags" },
];

export function TierBadges({ tier, compact = false }: { tier: number; compact?: boolean }) {
  const present = TIERS.filter((t) => tier & t.flag);
  if (!present.length) {
    return (
      <span className="tier tier-lookup" title="Lookup only: no evidence to match on">
        Lookup only
      </span>
    );
  }
  return (
    <span className="tiers" aria-label={`Evidence: ${present.map((t) => t.long).join("; ")}`}>
      {present.map((t) => (
        <span key={t.flag} className={`tier tier-${t.cls}`} title={t.long}>
          {compact ? t.label : t.long}
        </span>
      ))}
    </span>
  );
}
