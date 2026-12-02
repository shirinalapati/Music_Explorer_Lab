import { useEffect } from "react";
import { Deck } from "./deck/Deck";
import { Presenter } from "./deck/Presenter";
import { PrintDeck } from "./deck/PrintDeck";
import { Discover } from "./pages/Discover";
import { Explore } from "./pages/Explore";
import { Findings } from "./pages/Findings";
import { Methods } from "./pages/Methods";
import { navigate, useRoute } from "./lib/router";
import { clearDeckReturn, getDeckReturn, replaceFromParams } from "./lib/store";
import { REPO_URL } from "./config";

const NAV = [
  { path: "/discover", label: "Discover" },
  { path: "/explore", label: "Explore" },
  { path: "/findings", label: "Findings" },
  { path: "/methods", label: "Methods" },
];

const TITLES: Record<string, string> = {
  "/discover": "Discover",
  "/explore": "Explore",
  "/findings": "Findings",
  "/methods": "Methods & data",
  "/presentation": "Presentation",
  "/presenter": "Presenter view",
  "/print": "Slides (print)",
};

function Logo() {
  return (
    <svg viewBox="0 0 64 64" aria-hidden="true">
      <circle cx="32" cy="32" r="30" fill="#0b1426" stroke="#ffffff" strokeOpacity="0.25" strokeWidth="2" />
      <circle cx="32" cy="32" r="22" fill="none" stroke="#ffffff" strokeOpacity="0.18" strokeWidth="1.5" />
      <circle cx="32" cy="32" r="15" fill="none" stroke="#ffffff" strokeOpacity="0.18" strokeWidth="1.5" />
      <circle cx="32" cy="32" r="8" fill="#e8743b" />
      <circle cx="32" cy="32" r="2.5" fill="#0b1426" />
    </svg>
  );
}

export function App() {
  const route = useRoute();
  const path = route.path === "/" ? "/discover" : route.path;

  // Deep links (?s=...) restore songs and settings on any app route, including after refresh.
  useEffect(() => {
    if (["/discover", "/explore"].includes(path)) replaceFromParams(route.params);
  }, [path, route.params]);

  useEffect(() => {
    document.title = `${TITLES[path] ?? "Music Explorer"} · Music Explorer`;
  }, [path]);

  if (path === "/presentation") return <Deck />;
  if (path === "/presenter") return <Presenter />;
  if (path === "/print") return <PrintDeck />;

  const deckReturn = getDeckReturn();
  const page =
    path === "/explore" ? <Explore /> :
    path === "/findings" ? <Findings /> :
    path === "/methods" ? <Methods /> :
    <Discover />;

  return (
    <>
      <a className="skip" href="#main" onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus(); }}>Skip to content</a>
      <header className="topbar">
        <a className="brand" href="#/discover" aria-label="Music Explorer home">
          <Logo />
          <span>Music Explorer</span>
        </a>
        <nav className="nav" aria-label="Main">
          {NAV.map((n) => (
            <a key={n.path} href={`#${n.path}`} aria-current={path === n.path ? "page" : undefined}>{n.label}</a>
          ))}
        </nav>
        <span className="spacer" />
        <a className="btn-present" href="#/presentation" data-testid="present-button">
          <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="M1 2h14v9H1zM7 11v2H4v1h8v-1H9v-2" fill="none" stroke="currentColor" strokeWidth="1.5" /></svg>
          Present
        </a>
      </header>
      {deckReturn && (path === "/discover" || path === "/explore") && (
        <div className="return-bar" role="region" aria-label="Presentation">
          <span>Live demo from the presentation (slide {deckReturn.slide + 1}). Songs and settings stay as you leave them.</span>
          <span>
            <button className="btn-primary btn-small" onClick={() => navigate("/presentation", { s: deckReturn.slide + 1 })} data-testid="return-to-deck">
              Return to presentation
            </button>{" "}
            <button className="btn-link" onClick={() => { clearDeckReturn(); navigate(path, undefined, true); }}>Dismiss</button>
          </span>
        </div>
      )}
      <main id="main" tabIndex={-1}>{page}</main>
      <footer className="site-footer">
        Music Explorer — CS 133 final project by Shirin Alapati (San José State University). Data: MusicBrainz (CC0 core; tags CC BY-NC-SA 3.0),
        AcousticBrainz (CC0, historical snapshot to 2022), ListenBrainz (CC0, provenance-filtered window). Code: MIT. See <a href="#/methods">Methods &amp; data</a>.
        {" "}<span className="build-stamp">Build {__BUILD_SHA__ === "local" ? "local" : <a href={`${REPO_URL}/commit/${__BUILD_SHA__}`}>{__BUILD_SHA__.slice(0, 7)}</a>}.</span>
      </footer>
    </>
  );
}
