import { useManifest } from "../hooks/useRecommendations";
import { REPO_URL } from "../config";

export function Methods() {
  const { manifest: m, error } = useManifest();
  return (
    <div className="page prose methods">
      <h1>Methods &amp; data</h1>
      <p className="lede">
        How the catalog was built, how songs are compared and ranked, and what the app does not know. The full write-up, the
        scripts and every source checksum are in the <a href={REPO_URL}>project repository</a>.
      </p>
      {error && <p className="error-box">Catalog details could not be loaded ({error}).</p>}

      <h2>Data sources and licenses</h2>
      <div className="table-wrap">
        <table className="data-table">
          <thead><tr><th scope="col">Source</th><th scope="col">What it adds</th><th scope="col">Snapshot</th><th scope="col">License</th></tr></thead>
          <tbody>
            <tr>
              <td>MusicBrainz full export (core tables)</td>
              <td>Recording identity (MBIDs), titles, artist credits, release years, ISRCs, merge redirects, listed streaming links</td>
              <td>{m?.counts.mb_dump_label ?? "December 2026 dump"}</td>
              <td>CC0 1.0</td>
            </tr>
            <tr>
              <td>MusicBrainz supplementary data</td>
              <td>Community genre tags (recording, release-group and artist level)</td>
              <td>same dump</td>
              <td>CC BY-NC-SA 3.0 (non-commercial; attribution; share-alike)</td>
            </tr>
            <tr>
              <td>AcousticBrainz low-level feature dumps</td>
              <td>Measured tempo, key, loudness, danceability and more, computed from audio files by contributors' computers</td>
              <td>Final dump (project stopped collecting in 2022)</td>
              <td>CC0 1.0</td>
            </tr>
            <tr>
              <td>ListenBrainz incremental listen dumps</td>
              <td>Which recordings were played by the same listeners, within a dated window</td>
              <td>{m?.window.label ?? "recent window"}</td>
              <td>CC0 1.0</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p>
        Spotify is <strong>not</strong> a data source. Nothing from Spotify (audio, features, metadata, IDs, playlists or saved songs) is used
        to build or rank recommendations. Listens that ListenBrainz users imported from Spotify or Last.fm are removed before
        any counting, so the co-listening evidence is independent of those services.
      </p>
      <p>
        <strong>Previews are not data either.</strong> Pressing <em>Preview</em> on a result asks Apple's iTunes Search API for that song by
        title and artist and streams its 30-second clip, credited to iTunes with a “Listen on Apple Music” link, as Apple's terms require.
        The app plays only a clip whose artist and title match, never a different song. Nothing from Apple is stored or used to rank songs.
      </p>

      <h2>What counts as one song</h2>
      <ul>
        <li><strong>Canonical ID</strong>: the current MusicBrainz recording MBID. AcousticBrainz IDs that MusicBrainz later merged are followed to the surviving recording; IDs that no longer exist are dropped.</li>
        <li><strong>Several measurements of one recording</strong> are combined using the median of each numeric value, and the most common key and mode (ties go to the earliest submission). Impossible values (for example a tempo of 0 BPM) become “unknown”.</li>
        <li><strong>Redundant editions</strong> (the same take on a remaster, a compilation or a deluxe edition) collapse into one entry. <strong>Meaningful versions</strong> (live, remix, acoustic, demo, instrumental, edit, extended) stay separate and are labeled.</li>
        <li><strong>No fuzzy merging</strong>: different artist credits or different base titles never merge. ListenBrainz listens are matched by MBID or an exact normalized artist + title key, and only when that key points to exactly one catalog entry.</li>
        <li><strong>Missing means unknown</strong>, never zero. A song with no measured audio is never placed on the map.</li>
      </ul>

      <h2>Evidence levels</h2>
      <ul>
        <li><strong>Audio features</strong>: measured acoustic features (tempo, key, loudness…) from AcousticBrainz. This is analysis data, not sound you can play; any song can still have a preview.</li>
        <li><strong>Listeners</strong>: played by at least {m?.model.coFloor ?? 5} distinct ListenBrainz listeners in the window (a privacy floor; no usernames or histories are published).</li>
        <li><strong>Tags</strong>: community genre tags only, a weaker fallback that is always labeled.</li>
        <li><strong>Lookup only</strong>: the song can be found but cannot seed recommendations; the app says so and suggests usable alternatives.</li>
      </ul>

      <h2>Comparing two songs</h2>
      <p>Each feature is put on a common scale with a robust z-score (median and spread across the catalog), clipped at ±4 so one extreme value cannot dominate:</p>
      <p className="formula">z = clip((transform(x) − median) / spread, −4, 4) × weight</p>
      {m && (
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th scope="col">Feature</th><th scope="col">Unit</th><th scope="col">Typical range (10th–90th percentile)</th><th scope="col">In the model?</th><th scope="col">Meaning</th></tr></thead>
            <tbody>
              {m.features.map((f) => (
                <tr key={f.key}>
                  <td>{f.label}</td>
                  <td>{f.unit || "—"}</td>
                  <td>{f.key === "key" ? "—" : `${f.p10.toFixed(f.decimals)} – ${f.p90.toFixed(f.decimals)}`}</td>
                  <td>{f.z || f.key === "key" ? `yes${f.z ? ` (${f.z.transform === "none" ? "linear" : f.z.transform}, weight ${f.z.weight})` : ""}` : "shown only"}</td>
                  <td>{f.description}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p>
        <strong>Key</strong> is never compared as a raw code. Each key is placed on the circle of fifths at the position of its relative major
        (so A minor sits with C major), encoded as a point on a circle (cos, sin) plus a small major/minor term. Neighboring keys are therefore
        close and C is next to B♭ and G, not far from them. Tempo uses log₂(BPM), so 60 and 120 BPM are one step apart, like 120 and 240.
      </p>
      <p>Similarity shown in the app is <span className="formula">exp(−distance / τ)</span> with τ = {m?.simTau ?? "…"}: 1 is identical, and values near 0 are far apart. It is a relative closeness, not a probability that you will like a song.</p>

      <h2>Ranking with several favorites</h2>
      <ol>
        <li>For each favorite, take its {m?.model.K ?? 40} nearest recordings, found offline with an exact nearest-neighbor search over the full feature space (the map is only a 2-D picture of that space).</li>
        <li>Combine favorites: <span className="formula">relevance = best similarity + {m?.model.multiSeedBonus ?? 0.15} × second-best similarity</span>. Taking the best match (instead of averaging) keeps different tastes; the small bonus rewards songs that fit two favorites.</li>
        <li>Remove the favorites themselves, other versions of the same song, and anything you hid.</li>
        <li>Pick greedily: <span className="formula">score = (1 − λ) · relevance − λ · (max similarity to songs already picked)</span>, with λ = 0.8 × the variety setting. Each favorite gets a fair share of the list, and an artist appears at most twice (once with “Different artists only”).</li>
      </ol>

      <h2>How it was evaluated</h2>
      <p>
        Time split on ListenBrainz: favorites come from each test listener's earlier listening, and the hidden “answers” are the different songs that listener
        played later. Recall@10 and NDCG@10 are compared with a popularity baseline and other models, with bootstrap confidence intervals. See Findings for the numbers.
      </p>

      <h2>Privacy</h2>
      <ul>
        <li>No account is needed. Your favorites live in the page address and this browser's session storage; “Hide” uses this browser's local storage only.</li>
        <li>The published data contains no ListenBrainz usernames or listening histories, only aggregate counts at or above the privacy floor.</li>
        <li>Pressing <em>Preview</em> sends that song's title and artist (nothing about you) to Apple's iTunes Search API. Nothing is sent to Apple until you press it.</li>
        <li>Optional Spotify saved-song filtering is turned off in this deployment (see the README for why).</li>
      </ul>

      <h2>Known limits</h2>
      <ul>
        <li>AcousticBrainz stopped in 2022, so songs released later have no measured audio and fall back to co-listening or tags.</li>
        <li>ListenBrainz users are not typical listeners, and the window is short, so co-listening favors what that community played that month.</li>
        <li>Genre tags are sparse and uneven across languages and regions.</li>
        <li>“Similar” means close in these measurements. It does not mean you will enjoy the song.</li>
      </ul>
    </div>
  );
}
